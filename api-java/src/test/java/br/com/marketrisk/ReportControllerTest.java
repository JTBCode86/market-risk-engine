package br.com.marketrisk;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.startsWith;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.jayway.jsonpath.JsonPath;
import java.time.Duration;
import java.time.Instant;
import java.util.HashMap;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Primary;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

@SpringBootTest
@AutoConfigureMockMvc
class ReportControllerTest {

    private static final String URL = "/api/reports";
    private static final byte[] FILE = {'%', 'P', 'D', 'F', 0, (byte) 0xff, (byte) 0x80};

    @TestConfiguration
    static class Aws {

        @Bean
        @Primary
        MemoryS3 memoryS3() {
            return new MemoryS3();
        }

        @Bean
        @Primary
        MemorySqs memorySqs() {
            return new MemorySqs();
        }
    }

    @Autowired
    private MockMvc mvc;

    @Autowired
    private JdbcClient jdbc;

    @Autowired
    private ReportWorker worker;

    @Autowired
    private MemoryS3 s3;

    @Autowired
    private MemorySqs sqs;

    @MockBean
    private EngineClient engine;

    @BeforeEach
    void start() {
        jdbc.sql("delete from report_request").update();
        s3.files.clear();
        s3.down = false;
        sqs.waiting.clear();
        sqs.hidden.clear();
        sqs.delays.clear();
        sqs.down = false;
        when(engine.postSlow(any(), any())).thenReturn(ResponseEntity.ok(FILE));
    }

    @ParameterizedTest
    @ValueSource(strings = {"pdf", "excel"})
    void queuesGeneratesDownloadsAndDeletes(String format) throws Exception {
        String url = URL + "/" + create(format, "Ações 1/2 + 50%");
        verify(engine, never()).postSlow(any(), any());
        mvc.perform(get(URL))
                .andExpect(jsonPath("$[0].status").value("QUEUED"))
                .andExpect(jsonPath("$[0].size").isEmpty());
        mvc.perform(get(url + "/file")).andExpect(status().isNotFound());

        worker.poll();
        verify(engine).postSlow("/portfolio/report/" + format, Map.of("csv", "x"));
        assertThat(sqs.waiting).isEmpty();
        assertThat(sqs.hidden).isEmpty();
        assertThat(requests()).isZero();
        mvc.perform(get(URL))
                .andExpect(jsonPath("$.length()").value(1))
                .andExpect(jsonPath("$[0].status").value("READY"))
                .andExpect(jsonPath("$[0].portfolio").value("Ações 1/2 + 50%"))
                .andExpect(jsonPath("$[0].format").value(format))
                .andExpect(jsonPath("$[0].size").value(FILE.length))
                .andExpect(jsonPath("$[0].created_at").exists())
                .andExpect(jsonPath("$[0].key").doesNotExist());
        mvc.perform(get(url + "/file"))
                .andExpect(status().isOk())
                .andExpect(header().string("Content-Disposition", startsWith("attachment;")))
                .andExpect(content().bytes(FILE));

        mvc.perform(delete(url)).andExpect(status().isNoContent());
        assertThat(s3.files).isEmpty();
        mvc.perform(delete(url)).andExpect(status().isNotFound());
        mvc.perform(get(url + "/file")).andExpect(status().isNotFound());
    }

    /** A API nao conhece as partes do relatorio: tudo o que a tela escolhe chega ao engine. */
    @Test
    void theChoicesOfTheReportReachTheEngine() throws Exception {
        mvc.perform(post(URL)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"csv":"x","format":"pdf","parts":"risk,wealth","wealth_months":24,
                                 "monthly":500.5,"csv_adjusted":false,"income_months":null}
                                """))
                .andExpect(status().isAccepted());
        worker.poll();
        Map<String, String> expected = new HashMap<>(Map.of("csv", "x", "parts", "risk,wealth",
                "wealth_months", "24", "monthly", "500.5", "csv_adjusted", "false"));
        expected.put("income_months", null);
        verify(engine).postSlow("/portfolio/report/pdf", expected);
    }

    @Test
    void aMessageDeliveredTwiceGeneratesOnce() throws Exception {
        String id = create("pdf", "x");
        sqs.waiting.add(id);
        worker.poll();
        worker.poll();
        verify(engine, times(1)).postSlow(any(), any());
        assertThat(s3.files).hasSize(1);
        assertThat(sqs.hidden).isEmpty();
    }

    @Test
    void aPassingFailureIsTriedAgain() throws Exception {
        when(engine.postSlow(any(), any()))
                .thenReturn(EngineClient.error(HttpStatus.BAD_GATEWAY, "sem precos"))
                .thenReturn(ResponseEntity.ok(FILE));
        create("pdf", "x");
        worker.poll();
        mvc.perform(get(URL))
                .andExpect(jsonPath("$[0].status").value("QUEUED"))
                .andExpect(jsonPath("$[0].error").value("sem precos"));
        assertThat(sqs.delays).containsExactly(10);
        worker.poll();
        mvc.perform(get(URL)).andExpect(jsonPath("$[0].status").value("READY"));
    }

    @Test
    void afterThreeFailuresItStopsUntilAsked() throws Exception {
        when(engine.postSlow(any(), any()))
                .thenReturn(EngineClient.error(HttpStatus.BAD_GATEWAY, "sem precos"));
        String id = create("pdf", "x");
        for (int i = 0; i < 3; i++) {
            worker.poll();
        }
        mvc.perform(get(URL))
                .andExpect(jsonPath("$[0].status").value("FAILED"))
                .andExpect(jsonPath("$[0].error").value("sem precos"));
        // sem espera: na AWS, a quarta entrega vai para a fila de falhas
        assertThat(sqs.delays).containsExactly(10, 20, 0);
        worker.poll();
        verify(engine, times(3)).postSlow(any(), any());

        when(engine.postSlow(any(), any())).thenReturn(ResponseEntity.ok(FILE));
        mvc.perform(post(URL + "/" + id + "/retry"))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.status").value("QUEUED"))
                .andExpect(jsonPath("$.error").isEmpty());
        mvc.perform(post(URL + "/" + id + "/retry")).andExpect(status().isConflict());
        worker.poll();
        mvc.perform(get(URL)).andExpect(jsonPath("$[0].status").value("READY"));
        mvc.perform(post(URL + "/" + id + "/retry")).andExpect(status().isNotFound());
    }

    @Test
    void aBadPortfolioIsNotTriedAgain() throws Exception {
        when(engine.postSlow(any(), any())).thenReturn(ResponseEntity.unprocessableEntity()
                .body("{\"detail\":[\"linha 2\",{\"msg\":\"campo\"}]}".getBytes()));
        create("pdf", "x");
        worker.poll();
        mvc.perform(get(URL))
                .andExpect(jsonPath("$[0].status").value("FAILED"))
                .andExpect(jsonPath("$[0].error").value("linha 2\ncampo"));
        assertThat(sqs.waiting).isEmpty();
        assertThat(sqs.hidden).isEmpty();
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "nada", "{}", "{\"detail\":\" \"}", "{\"detail\":[{\"loc\":1}]}"})
    void aFailureWithoutAReasonStillSaysSomething(String body) throws Exception {
        when(engine.postSlow(any(), any()))
                .thenReturn(ResponseEntity.unprocessableEntity().body(body.getBytes()));
        create("pdf", "x");
        worker.poll();
        mvc.perform(get(URL))
                .andExpect(jsonPath("$[0].status").value("FAILED"))
                .andExpect(jsonPath("$[0].error").value("erro no servico de calculo"));
    }

    @Test
    void anUnreadableRequestEndsAsFailed() throws Exception {
        String id = create("pdf", "x");
        jdbc.sql("update report_request set payload = 'nada'").update();
        for (int i = 0; i < ReportWorker.MAX_ATTEMPTS; i++) {
            assertThatThrownBy(worker::poll).isInstanceOf(IllegalStateException.class);
            // a fila entrega de novo o que nao foi apagado
            sqs.waiting.add(id);
        }
        worker.recover(Instant.now().plus(ReportWorker.STUCK_AFTER).plus(Duration.ofSeconds(5)));
        verify(engine, never()).postSlow(any(), any());
        mvc.perform(get(URL)).andExpect(jsonPath("$[0].status").value("FAILED"));
    }

    @Test
    void aRetryWithoutTheQueueStaysFailed() throws Exception {
        when(engine.postSlow(any(), any()))
                .thenReturn(EngineClient.error(HttpStatus.UNPROCESSABLE_ENTITY, "linha 2"));
        String id = create("pdf", "x");
        worker.poll();
        sqs.down = true;
        mvc.perform(post(URL + "/" + id + "/retry")).andExpect(status().isServiceUnavailable());
        mvc.perform(get(URL))
                .andExpect(jsonPath("$[0].status").value("FAILED"))
                .andExpect(jsonPath("$[0].error").value("fila de relatorios indisponivel"));
    }

    @Test
    void aDatabaseFailureIsNotBlamedOnTheStorage() throws Exception {
        jdbc.sql("alter table report_request rename to fora_do_ar").update();
        try {
            mvc.perform(get(URL))
                    .andExpect(status().isInternalServerError())
                    .andExpect(jsonPath("$.detail").value("banco de dados indisponivel"));
        } finally {
            jdbc.sql("alter table fora_do_ar rename to report_request").update();
        }
    }

    @Test
    void aFailureToStoreIsTriedAgain() throws Exception {
        create("pdf", "x");
        s3.down = true;
        worker.poll();
        s3.down = false;
        mvc.perform(get(URL)).andExpect(
                jsonPath("$[0].error").value("armazenamento de relatorios indisponivel"));
        worker.poll();
        assertThat(s3.files).hasSize(1);
    }

    @Test
    void aReportCanBeCancelled() throws Exception {
        String waiting = create("pdf", "x");
        mvc.perform(delete(URL + "/" + waiting)).andExpect(status().isNoContent());
        worker.poll();
        verify(engine, never()).postSlow(any(), any());
        assertThat(sqs.hidden).isEmpty();

        // durante o calculo
        when(engine.postSlow(any(), any())).thenAnswer(call -> {
            jdbc.sql("delete from report_request").update();
            return ResponseEntity.ok(FILE);
        });
        create("pdf", "x");
        worker.poll();
        assertThat(s3.files).isEmpty();
        assertThat(sqs.hidden).isEmpty();
    }

    @Test
    void aLostMessageIsSentAgain() throws Exception {
        String id = create("pdf", "x");
        sqs.waiting.clear();
        Instant later = Instant.now().plus(ReportWorker.STUCK_AFTER).plus(Duration.ofSeconds(5));
        worker.recover(Instant.now());
        assertThat(sqs.waiting).isEmpty();
        worker.recover(later);
        assertThat(sqs.waiting).containsExactly(id);
        // tres tentativas interrompidas no meio, como em uma queda da API
        jdbc.sql("update report_request set status = 'RUNNING', attempts = 3").update();
        worker.recover(later);
        assertThat(sqs.waiting).hasSize(1);
        mvc.perform(get(URL)).andExpect(jsonPath("$[0].status").value("FAILED"));
    }

    @Test
    void listsTheNewestFirstAndIgnoresOtherFiles() throws Exception {
        s3.files.put("reports/20260101000000-aaaaaaaa/velho.pdf", FILE);
        s3.files.put("reports/20260201000000-aaaaaaaa/novo.xlsx", FILE);
        s3.files.put("reports/outro.txt", FILE);
        create("pdf", "pedido");
        mvc.perform(get(URL))
                .andExpect(jsonPath("$[*].portfolio", contains("pedido", "novo", "velho")));
    }

    @Test
    void keepsTheOrderOfReportsFromTheSameSecond() throws Exception {
        for (int i = 0; i < 5; i++) {
            create("pdf", "r" + i);
            worker.poll();
            Thread.sleep(2);
        }
        mvc.perform(get(URL))
                .andExpect(jsonPath("$[*].portfolio", contains("r4", "r3", "r2", "r1", "r0")));
    }

    @Test
    void anUnnamedPortfolioIsStored() throws Exception {
        send("pdf", " ").andExpect(jsonPath("$.portfolio").value("Sem nome"));
    }

    @Test
    void rejectsBadRequests() throws Exception {
        send("word", "x").andExpect(status().isUnprocessableEntity());
        send("pdf", "a".repeat(61)).andExpect(status().isUnprocessableEntity());
        for (String body : new String[] {"{\"format\":\"pdf\"}", "{\"csv\":\"x\"}"}) {
            mvc.perform(post(URL).contentType(MediaType.APPLICATION_JSON).content(body))
                    .andExpect(status().isUnprocessableEntity());
        }
        assertThat(requests()).isZero();
    }

    @Test
    void withoutStorageOrQueueNothingIsRequested() throws Exception {
        s3.down = true;
        send("pdf", "x")
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.detail").value("armazenamento de relatorios indisponivel"));
        mvc.perform(get(URL)).andExpect(status().isServiceUnavailable());
        s3.down = false;
        sqs.down = true;
        send("pdf", "x").andExpect(status().isServiceUnavailable());
        assertThat(requests()).isZero();
    }

    @Test
    void anIdCannotReachOtherFiles() throws Exception {
        s3.files.put("reports/20260101000000-aaaaaaaa/a.pdf", FILE);
        mvc.perform(get(URL + "/2026/file")).andExpect(status().isNotFound());
        mvc.perform(delete(URL + "/20260101000000")).andExpect(status().isNotFound());
        assertThat(s3.files).hasSize(1);
    }

    private long requests() {
        return jdbc.sql("select count(*) from report_request").query(Long.class).single();
    }

    private String create(String format, String portfolio) throws Exception {
        return JsonPath.read(send(format, portfolio)
                .andExpect(status().isAccepted())
                .andReturn().getResponse().getContentAsString(), "$.id");
    }

    private ResultActions send(String format, String portfolio) throws Exception {
        return mvc.perform(post(URL)
                .contentType(MediaType.APPLICATION_JSON)
                .content("{\"csv\":\"x\",\"format\":\"%s\",\"portfolio\":\"%s\"}"
                        .formatted(format, portfolio)));
    }
}
