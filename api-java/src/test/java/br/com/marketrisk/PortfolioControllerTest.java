package br.com.marketrisk;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

/** Testa o controller contra um engine falso, servido por HTTP de verdade. */
class PortfolioControllerTest {

    private final CountDownLatch release = new CountDownLatch(1);
    private final AtomicReference<String> received = new AtomicReference<>();
    private ExecutorService executor;
    private HttpServer engine;

    @BeforeEach
    void startEngine() throws IOException {
        engine = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        executor = Executors.newCachedThreadPool();
        engine.setExecutor(executor);
        engine.start();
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
    void returns503WhenEngineIsDown() throws Exception {
        engine.stop(0);
        validate()
                .andExpect(status().isServiceUnavailable())
                .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.detail").value("servico de calculo indisponivel"));
    }

    @Test
    void returns504WhenEngineIsSlow() throws Exception {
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

    private void engineResponds(int status, String contentType, String body) {
        engine.createContext("/portfolio/validate", exchange -> {
            received.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type", contentType);
            exchange.sendResponseHeaders(status, bytes.length);
            exchange.getResponseBody().write(bytes);
            exchange.close();
        });
    }

    private ResultActions validate() throws Exception {
        String url = "http://" + engine.getAddress().getAddress().getHostAddress()
                + ":" + engine.getAddress().getPort();
        var controller =
                new PortfolioController(url, Duration.ofSeconds(1), Duration.ofMillis(500));
        return MockMvcBuilders.standaloneSetup(controller).build()
                .perform(post("/api/portfolio/validate")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"csv\":\"x\"}"));
    }
}
