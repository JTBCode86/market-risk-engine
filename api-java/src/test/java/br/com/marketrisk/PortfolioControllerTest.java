package br.com.marketrisk;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import br.com.marketrisk.limit.LimitMonitor;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockMvcRequestBuilders;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

/** Testa o controller contra um engine falso, servido por HTTP de verdade. */
class PortfolioControllerTest {

    private final CountDownLatch release = new CountDownLatch(1);
    private final AtomicReference<String> received = new AtomicReference<>();
    // folga para a primeira chamada em maquina lenta; so os testes de lentidao reduzem
    private Duration readTimeout = Duration.ofSeconds(20);
    private Duration varReadTimeout = Duration.ofSeconds(20);
    private final LimitMonitor limits = mock(LimitMonitor.class);
    private ExecutorService executor;
    private HttpServer engine;

    @BeforeEach
    void startEngine() throws IOException {
        engine = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        executor = Executors.newCachedThreadPool();
        engine.setExecutor(executor);
        engine.start();
        when(limits.addTo(any(), any())).thenAnswer(call -> call.getArgument(0));
    }

    @AfterEach
    void stopEngine() {
        release.countDown();
        engine.stop(0);
        executor.shutdownNow();
    }

    @Test
    void forwardsSuccessAsJson() throws Exception {
        engineResponds(200, "application/json", "{\"positions\":8}");
        validate()
                .andExpect(status().isOk())
                .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.positions").value(8));
        assertThat(received.get()).isEqualTo("{\"csv\":\"x\"}");
    }

    @Test
    void forwardsValidationErrorAsJsonKeepingAccents() throws Exception {
        String body = "{\"detail\":[\"linha 2: ação inválida\"]}";
        engineResponds(422, "application/json", body);
        validate()
                .andExpect(status().isUnprocessableEntity())
                .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                .andExpect(content().bytes(body.getBytes(StandardCharsets.UTF_8)));
    }

    @Test
    void keepsContentTypeOfNonJsonErrors() throws Exception {
        engineResponds(500, "text/plain", "Internal Server Error");
        validate()
                .andExpect(status().isInternalServerError())
                .andExpect(content().contentType(MediaType.TEXT_PLAIN))
                .andExpect(content().string("Internal Server Error"));
    }

    @Test
    void forwardsMarketIndicators() throws Exception {
        engineResponds("/market/indicators", 200, "application/json", "{\"missing\":[\"eur\"]}");
        MockMvcBuilders.standaloneSetup(new MarketController(client())).build()
                .perform(MockMvcRequestBuilders.get("/api/market/indicators"))
                .andExpect(status().isOk())
                .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.missing[0]").value("eur"));
        assertThat(received.get()).isEmpty();
    }

    @Test
    void returns503WhenEngineIsDown() throws Exception {
        engine.stop(0);
        validate()
                .andExpect(status().isServiceUnavailable())
                .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.detail").value("servico de calculo indisponivel"));
    }

    @Test
    void returns504WhenEngineIsSlow() throws Exception {
        readTimeout = Duration.ofMillis(300);
        engine.createContext("/portfolio/validate", exchange -> {
            try {
                release.await();
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
            exchange.close();
        });
        validate()
                .andExpect(status().isGatewayTimeout())
                .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.detail").value("servico de calculo demorou para responder"));
    }

    @Test
    void forwardsVarResult() throws Exception {
        engineResponds("/portfolio/var", 200, "application/json", "{\"observations\":247}");
        valueAtRisk()
                .andExpect(status().isOk())
                .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.observations").value(247));
        assertThat(received.get()).isEqualTo("{\"csv\":\"x\"}");
    }

    @Test
    void forwardsVarErrors() throws Exception {
        engineResponds("/portfolio/var", 502, "application/json", "{\"detail\":\"sem precos\"}");
        valueAtRisk()
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.detail").value("sem precos"));
        verify(limits, never()).addTo(any(), any());
    }

    @Test
    void addsTheLimitCheckToTheVarResult() throws Exception {
        when(limits.addTo(any(), any())).thenReturn("{\"limits\":{}}".getBytes(StandardCharsets.UTF_8));
        engineResponds("/portfolio/var", 200, "application/json", "{\"observations\":247}");
        valueAtRisk().andExpect(status().isOk()).andExpect(jsonPath("$.limits").exists());
    }

    @Test
    void thePortfolioNameGoesToTheHistoryAndNotToTheEngine() throws Exception {
        engineResponds("/portfolio/var", 200, "application/json", "{}");
        post("var", "{\"csv\":\"x\",\"portfolio\":\" Ações \"}").andExpect(status().isOk());
        assertThat(received.get()).isEqualTo("{\"csv\":\"x\"}");
        verify(limits).addTo(any(), eq("Ações"));
        post("var", "{\"csv\":\"x\",\"portfolio\":\"  \"}").andExpect(status().isOk());
        verify(limits).addTo(any(), eq(null));
    }

    @Test
    void rejectsALongPortfolioNameBeforeCalculating() throws Exception {
        engineResponds("/portfolio/var", 200, "application/json", "{}");
        post("var", "{\"csv\":\"x\",\"portfolio\":\"" + "a".repeat(61) + "\"}")
                .andExpect(status().isUnprocessableEntity());
        assertThat(received.get()).isNull();
    }

    @Test
    void returns502WhenTheVarResultCannotBeRead() throws Exception {
        when(limits.addTo(any(), any())).thenThrow(new IOException("invalido"));
        engineResponds("/portfolio/var", 200, "application/json", "{");
        valueAtRisk()
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.detail").value("resposta invalida do servico de calculo"));
    }

    @Test
    void forwardsBacktestWithTheLongerTimeout() throws Exception {
        readTimeout = Duration.ofMillis(300);
        engineRespondsAfter(Duration.ofMillis(1000), "/portfolio/backtest");
        post("backtest").andExpect(status().isOk());
    }

    @Test
    void forwardsWealthWithTheLongerTimeout() throws Exception {
        readTimeout = Duration.ofMillis(300);
        engineRespondsAfter(Duration.ofMillis(1000), "/portfolio/wealth");
        post("wealth").andExpect(status().isOk());
    }

    @Test
    void forwardsIncomeWithTheLongerTimeout() throws Exception {
        readTimeout = Duration.ofMillis(300);
        engineRespondsAfter(Duration.ofMillis(1000), "/portfolio/income");
        post("income").andExpect(status().isOk());
    }

    @Test
    void forwardsStressWithTheLongerTimeout() throws Exception {
        readTimeout = Duration.ofMillis(300);
        engineRespondsAfter(Duration.ofMillis(1000), "/portfolio/stress");
        post("stress").andExpect(status().isOk());
    }

    @Test
    void forwardsReportFilesUnchanged() throws Exception {
        byte[] file = {'%', 'P', 'D', 'F', 0, (byte) 0xff, (byte) 0x80};
        for (String format : new String[] {"pdf", "excel"}) {
            engine.createContext("/portfolio/report/" + format, exchange -> {
                exchange.getResponseHeaders().set("Content-Type", "application/pdf");
                exchange.getResponseHeaders()
                        .set("Content-Disposition", "attachment; filename=\"r.pdf\"");
                exchange.sendResponseHeaders(200, file.length);
                exchange.getResponseBody().write(file);
                exchange.close();
            });
            post("report/" + format)
                    .andExpect(status().isOk())
                    .andExpect(content().contentType(MediaType.APPLICATION_PDF))
                    .andExpect(header().string("Content-Disposition", "attachment; filename=\"r.pdf\""))
                    .andExpect(content().bytes(file));
        }
    }

    @Test
    void varWaitsLongerThanValidate() throws Exception {
        readTimeout = Duration.ofMillis(300);
        engineRespondsAfter(Duration.ofMillis(1000), "/portfolio/validate");
        engineRespondsAfter(Duration.ofMillis(1000), "/portfolio/var");
        validate().andExpect(status().isGatewayTimeout());
        valueAtRisk().andExpect(status().isOk());
    }

    @Test
    void returns504WhenVarExceedsItsOwnTimeout() throws Exception {
        varReadTimeout = Duration.ofMillis(300);
        engineRespondsAfter(Duration.ofSeconds(30), "/portfolio/var");
        valueAtRisk().andExpect(status().isGatewayTimeout());
    }

    private void engineRespondsAfter(Duration delay, String path) {
        engine.createContext(path, exchange -> {
            try {
                release.await(delay.toMillis(), TimeUnit.MILLISECONDS);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
            exchange.sendResponseHeaders(200, -1);
            exchange.close();
        });
    }

    private void engineResponds(int status, String contentType, String body) {
        engineResponds("/portfolio/validate", status, contentType, body);
    }

    private void engineResponds(String path, int status, String contentType, String body) {
        engine.createContext(path, exchange -> {
            received.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type", contentType);
            exchange.sendResponseHeaders(status, bytes.length);
            exchange.getResponseBody().write(bytes);
            exchange.close();
        });
    }

    private EngineClient client() {
        String url = "http://" + engine.getAddress().getAddress().getHostAddress()
                + ":" + engine.getAddress().getPort();
        return new EngineClient(url, Duration.ofSeconds(5), readTimeout, varReadTimeout);
    }

    private ResultActions validate() throws Exception {
        return post("validate");
    }

    private ResultActions valueAtRisk() throws Exception {
        return post("var");
    }

    private ResultActions post(String operation) throws Exception {
        return post(operation, "{\"csv\":\"x\"}");
    }

    private ResultActions post(String operation, String body) throws Exception {
        return MockMvcBuilders.standaloneSetup(new PortfolioController(client(), limits)).build()
                .perform(MockMvcRequestBuilders.post("/api/portfolio/" + operation)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body));
    }
}
