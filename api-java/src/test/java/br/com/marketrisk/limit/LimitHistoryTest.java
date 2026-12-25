package br.com.marketrisk.limit;

import static org.hamcrest.Matchers.contains;
import static org.hamcrest.Matchers.empty;
import static org.hamcrest.Matchers.hasSize;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest
@AutoConfigureMockMvc
class LimitHistoryTest {

    @Autowired
    private MockMvc mvc;

    @Autowired
    private JdbcClient jdbc;

    @Autowired
    private LimitCheckRepository checks;

    @BeforeEach
    void clear() {
        jdbc.sql("delete from limit_check").update();
    }

    @Test
    void keepsEachPortfolioApartInTimeOrder() throws Exception {
        checks.save("Ações & FIIs", List.of(usage("1000", "812.345678901"), usage("500", "600")));
        checks.save("Ações & FIIs", List.of(usage("2000", "900")));
        checks.save("Outra", List.of(usage("10", "1")));

        mvc.perform(get("/api/limits/history").param("portfolio", "Ações & FIIs"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].limit_amount", contains(1000.0, 500.0, 2000.0)))
                .andExpect(jsonPath("$[*].status", contains("WARNING", "BREACHED", "OK")))
                .andExpect(jsonPath("$[0].var_amount").value(812.345678901))
                .andExpect(jsonPath("$[0].usage").value(0.812345678901))
                .andExpect(jsonPath("$[0].scope").value("PORTFOLIO"))
                .andExpect(jsonPath("$[0].checked_at").isNotEmpty());
        mvc.perform(get("/api/limits/portfolios"))
                .andExpect(jsonPath("$", contains("Ações & FIIs", "Outra")));
    }

    @Test
    void leavesOutChecksOlderThanAYear() throws Exception {
        checks.save("A", List.of(usage("10", "1")));
        jdbc.sql("update limit_check set checked_at = :old")
                .param("old", OffsetDateTime.now().minusDays(366)).update();
        checks.save("A", List.of(usage("20", "1")));
        mvc.perform(get("/api/limits/history").param("portfolio", "A"))
                .andExpect(jsonPath("$", hasSize(1)))
                .andExpect(jsonPath("$[0].limit_amount").value(20.0));
    }

    @Test
    void anUnknownPortfolioHasNoHistory() throws Exception {
        mvc.perform(get("/api/limits/history").param("portfolio", "X"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", empty()));
        mvc.perform(get("/api/limits/history")).andExpect(status().isBadRequest());
    }

    private static LimitUsage usage(String limit, String var) {
        return LimitUsage.of(
                new VarLimit(1, "PORTFOLIO", "historical", new BigDecimal("0.99"), 1,
                        new BigDecimal(limit), new BigDecimal("0.8"), OffsetDateTime.now()),
                new BigDecimal(var));
    }
}
