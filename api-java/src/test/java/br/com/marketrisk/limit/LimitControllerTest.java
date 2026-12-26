package br.com.marketrisk.limit;

import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.startsWith;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.jayway.jsonpath.JsonPath;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

@SpringBootTest
@AutoConfigureMockMvc
class LimitControllerTest {

    private static final String LIMIT = """
            {"scope": "PORTFOLIO", "method": "historical", "confidence": 0.99,
             "horizon_days": 1, "amount": 1500.50, "warning_pct": 0.75}""";

    @Autowired
    private MockMvc mvc;

    @Autowired
    private JdbcClient jdbc;

    @BeforeEach
    void clear() {
        jdbc.sql("delete from var_limit").update();
    }

    @Test
    void createsAndReadsALimit() throws Exception {
        send(post("/api/limits"), LIMIT)
                .andExpect(status().isCreated())
                .andExpect(header().string("Location", startsWith("/api/limits/")));
        mvc.perform(get("/api/limits/" + onlyId()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.scope").value("PORTFOLIO"))
                .andExpect(jsonPath("$.method").value("historical"))
                .andExpect(jsonPath("$.confidence").value(0.99))
                .andExpect(jsonPath("$.horizon_days").value(1))
                .andExpect(jsonPath("$.amount").value(1500.50))
                .andExpect(jsonPath("$.warning_pct").value(0.75))
                .andExpect(jsonPath("$.updated_at").isNotEmpty());
    }

    @Test
    void warningDefaultsToEightyPercent() throws Exception {
        send(post("/api/limits"), LIMIT.replace(", \"warning_pct\": 0.75", ""))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.warning_pct").value(0.8));
    }

    @Test
    void sameCaseIsRejectedButOtherCasesAreNot() throws Exception {
        send(post("/api/limits"), LIMIT).andExpect(status().isCreated());
        send(post("/api/limits"), LIMIT.replace("1500.50", "9")).andExpect(status().isConflict());
        send(post("/api/limits"), LIMIT.replace("PORTFOLIO", "ACAO"))
                .andExpect(status().isCreated());
        mvc.perform(get("/api/limits"))
                .andExpect(jsonPath("$", hasSize(2)))
                .andExpect(jsonPath("$[*].scope", contains("PORTFOLIO", "ACAO")));
    }

    @Test
    void replacesALimit() throws Exception {
        send(post("/api/limits"), LIMIT);
        long id = onlyId();
        send(put("/api/limits/" + id), LIMIT.replace("1500.50", "2000"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value(id))
                .andExpect(jsonPath("$.amount").value(2000));
        send(post("/api/limits"), LIMIT.replace("historical", "parametric"));
        send(put("/api/limits/" + id), LIMIT.replace("historical", "parametric"))
                .andExpect(status().isConflict());
    }

    @Test
    void deletesALimit() throws Exception {
        send(post("/api/limits"), LIMIT);
        String url = "/api/limits/" + onlyId();
        mvc.perform(delete(url)).andExpect(status().isNoContent());
        mvc.perform(delete(url)).andExpect(status().isNotFound());
        mvc.perform(get(url)).andExpect(status().isNotFound());
        send(put(url), LIMIT)
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.detail").value("limite nao encontrado"));
        mvc.perform(get("/api/limits/abc")).andExpect(status().isNotFound());
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', textBlock = """
            "PORTFOLIO"  | "BTC"   | scope
            "historical" | null    | method
            "historical" | "media" | method
            0.99         | 0.975   | confidence
            0.99         | 99      | confidence
            : 1,         | : 5,    | horizon_days
            1500.50      | 0       | amount
            1500.50      | -10     | amount
            1500.50      | 10.123  | amount
            1500.50      | 1e400   | amount
            1500.50      | "abc"   | amount
            0.75         | 80      | warning_pct
            0.75         | 1       | warning_pct
            0.75         | 0       | warning_pct
            0.75         | 0.8001  | warning_pct
            "amount"     | "valor" | valor
            """, quoteCharacter = '\'')
    void explainsInvalidFields(String original, String changed, String field) throws Exception {
        send(post("/api/limits"), LIMIT.replace(original, changed))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.detail", hasSize(1)))
                .andExpect(jsonPath("$.detail[0]").value(startsWith(field + ": ")));
        mvc.perform(get("/api/limits")).andExpect(jsonPath("$", hasSize(0)));
    }

    @Test
    void listsAllProblemsAtOnce() throws Exception {
        send(post("/api/limits"), "{}").andExpect(jsonPath("$.detail", hasSize(5)));
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "nada", "[]", "null"})
    void rejectsABodyThatIsNotALimit(String body) throws Exception {
        send(post("/api/limits"), body)
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.detail[0]").value(startsWith("corpo invalido")));
    }

    @Test
    void aDatabaseFailureIsExplained() throws Exception {
        jdbc.sql("alter table var_limit rename to fora_do_ar").update();
        try {
            mvc.perform(get("/api/limits"))
                    .andExpect(status().isServiceUnavailable())
                    .andExpect(jsonPath("$.detail").value("banco de dados indisponivel"));
        } finally {
            jdbc.sql("alter table fora_do_ar rename to var_limit").update();
        }
    }

    private ResultActions send(MockHttpServletRequestBuilder request, String body)
            throws Exception {
        return mvc.perform(request.contentType(MediaType.APPLICATION_JSON).content(body));
    }

    private long onlyId() throws Exception {
        String body = mvc.perform(get("/api/limits")).andReturn().getResponse().getContentAsString();
        return ((Number) JsonPath.read(body, "$[0].id")).longValue();
    }
}
