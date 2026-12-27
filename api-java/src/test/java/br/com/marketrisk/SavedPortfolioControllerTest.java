package br.com.marketrisk;

import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.hasSize;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.jayway.jsonpath.JsonPath;
import java.util.HashMap;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

@SpringBootTest
@AutoConfigureMockMvc
class SavedPortfolioControllerTest {

    private static final String URL = "/api/portfolios";

    @Autowired
    private MockMvc mvc;

    @Autowired
    private JdbcClient jdbc;

    @MockBean
    private EngineClient engine;

    @BeforeEach
    void clear() {
        jdbc.sql("delete from saved_portfolio").update();
        when(engine.post(any(), any())).thenReturn(ResponseEntity.ok(new byte[0]));
    }

    @Test
    void savesListsAndOpens() throws Exception {
        long id = create(" Ações ", "a;b\n1;2\n", "date,X\n");
        verify(engine).post("/portfolio/validate", Map.of("csv", "a;b\n1;2\n"));
        create("aposentadoria", "x", null);
        mvc.perform(get(URL))
                .andExpect(jsonPath("$[*].name", contains("aposentadoria", "Ações")))
                .andExpect(jsonPath("$[0].updated_at").isNotEmpty())
                .andExpect(jsonPath("$[0].csv").doesNotExist());
        mvc.perform(get(URL + "/" + id))
                .andExpect(jsonPath("$.name").value("Ações"))
                .andExpect(jsonPath("$.csv").value("a;b\n1;2\n"))
                .andExpect(jsonPath("$.prices_csv").value("date,X\n"));
    }

    @Test
    void replacesAndRenames() throws Exception {
        long id = create("A", "x", "p");
        create("B", "y", null);
        send(put(URL + "/" + id), "C", "z", null)
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value(id))
                .andExpect(jsonPath("$.name").value("C"))
                .andExpect(jsonPath("$.csv").value("z"))
                .andExpect(jsonPath("$.prices_csv").isEmpty());
        send(put(URL + "/" + id), "B", "z", null).andExpect(status().isConflict());
        send(post(URL), "B", "z", null)
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.detail").value("ja existe uma carteira com este nome"));
    }

    @Test
    void keepsTheDividendsOfTheStocks() throws Exception {
        Map<String, String> body = new HashMap<>(
                Map.of("name", "A", "csv", "x", "dividends_csv", "ticker,type\n"));
        String saved = send(post(URL), body)
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.dividends_csv").value("ticker,type\n"))
                .andExpect(jsonPath("$.prices_csv").isEmpty())
                .andReturn().getResponse().getContentAsString();
        String url = URL + "/" + JsonPath.read(saved, "$.id");
        body.put("dividends_csv", "outro");
        send(put(url), body).andExpect(status().isOk());
        mvc.perform(get(url)).andExpect(jsonPath("$.dividends_csv").value("outro"));
        body.remove("dividends_csv");
        send(put(url), body).andExpect(jsonPath("$.dividends_csv").isEmpty());
        body.put("dividends_csv", "d".repeat(5_000_001));
        send(put(url), body).andExpect(status().isUnprocessableEntity());
    }

    @Test
    void deletes() throws Exception {
        String url = URL + "/" + create("A", "x", null);
        mvc.perform(delete(url)).andExpect(status().isNoContent());
        mvc.perform(delete(url)).andExpect(status().isNotFound());
        mvc.perform(get(url)).andExpect(status().isNotFound());
        send(put(url), "A", "x", null).andExpect(status().isNotFound());
    }

    @Test
    void refusesWhatTheEngineRefuses() throws Exception {
        when(engine.post(any(), eq(Map.of("csv", "ruim"))))
                .thenReturn(EngineClient.error(HttpStatus.UNPROCESSABLE_ENTITY, "linha 2: ruim"));
        send(post(URL), "A", "ruim", null)
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.detail").value("linha 2: ruim"));
        mvc.perform(get(URL)).andExpect(jsonPath("$", hasSize(0)));
    }

    @Test
    void refusesIncompleteOrHugeRequests() throws Exception {
        send(post(URL), " ", "x", null).andExpect(status().isUnprocessableEntity());
        send(post(URL), null, "x", null).andExpect(status().isUnprocessableEntity());
        send(post(URL), "a".repeat(61), "x", null).andExpect(status().isUnprocessableEntity());
        send(post(URL), "A", null, null).andExpect(status().isUnprocessableEntity());
        send(post(URL), "A", "x".repeat(5_000_001), null)
                .andExpect(status().isUnprocessableEntity());
        send(post(URL), "A", "x", "p".repeat(5_000_001)).andExpect(status().isUnprocessableEntity());
        verify(engine, never()).post(any(), any());
    }

    @Test
    void aDatabaseFailureIsExplained() throws Exception {
        jdbc.sql("alter table saved_portfolio rename to fora_do_ar").update();
        try {
            mvc.perform(get("/api/portfolios"))
                    .andExpect(status().isServiceUnavailable())
                    .andExpect(jsonPath("$.detail").value("banco de dados indisponivel"));
        } finally {
            jdbc.sql("alter table fora_do_ar rename to saved_portfolio").update();
        }
    }

    private long create(String name, String csv, String prices) throws Exception {
        String body = send(post(URL), name, csv, prices)
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        return ((Number) JsonPath.read(body, "$.id")).longValue();
    }

    private ResultActions send(
            MockHttpServletRequestBuilder request, String name, String csv, String prices)
            throws Exception {
        Map<String, String> body = new HashMap<>();
        body.put("name", name);
        body.put("csv", csv);
        body.put("prices_csv", prices);
        return send(request, body);
    }

    private ResultActions send(MockHttpServletRequestBuilder request, Map<String, String> body)
            throws Exception {
        return mvc.perform(request.contentType(MediaType.APPLICATION_JSON)
                .content(new ObjectMapper().writeValueAsString(body)));
    }
}
