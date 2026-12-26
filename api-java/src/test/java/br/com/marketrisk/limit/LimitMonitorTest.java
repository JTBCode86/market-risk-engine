package br.com.marketrisk.limit;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.within;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.dao.DataAccessResourceFailureException;

class LimitMonitorTest {

    private static final String REPORT = """
            {"market_value": 1234.5, "nota": "ação", "nulo": null,
             "results": [
              {"method": "historical", "confidence": 0.95, "horizon_days": 1, "amount": 500.0},
              {"method": "historical", "confidence": 0.99, "horizon_days": 1, "amount": 800.0},
              {"method": "historical", "confidence": 0.99, "horizon_days": 10, "amount": 2500.0},
              {"method": "parametric", "confidence": 0.99, "horizon_days": 1, "amount": 700.0}],
             "by_class": [
              {"asset_class": "ACAO", "method": "historical", "confidence": 0.99,
               "horizon_days": 1, "amount": 600.0},
              {"asset_class": "FII", "method": "historical", "confidence": 0.99,
               "horizon_days": 1, "amount": 90.0}]}""";

    private final LimitRepository limits = mock(LimitRepository.class);
    private final LimitCheckRepository checks = mock(LimitCheckRepository.class);
    private final ObjectMapper json = new ObjectMapper();
    private final LimitMonitor monitor = new LimitMonitor(limits, checks, json);

    @ParameterizedTest
    @CsvSource({
        "1000.01, OK",        // logo abaixo de 80%
        "1000.00, WARNING",   // exatamente 80%
        "800.00, WARNING",    // exatamente 100%: ainda cabe
        "799.99, BREACHED"})
    void classifiesAtTheEdges(String amount, String status) throws Exception {
        when(limits.findAll()).thenReturn(List.of(limit(7, "PORTFOLIO", 1, amount)));
        JsonNode result = check();
        JsonNode item = result.path("items").path(0);
        assertThat(result.path("status").asText()).isEqualTo(status);
        assertThat(item.path("status").asText()).isEqualTo(status);
        assertThat(item.path("limit_id").asLong()).isEqualTo(7);
        assertThat(item.path("var_amount").asDouble()).isEqualTo(800);
        assertThat(item.path("usage").asDouble())
                .isCloseTo(800 / Double.parseDouble(amount), within(1e-12));
    }

    @Test
    void matchesScopeAndHorizonAndReportsTheWorstStatus() throws Exception {
        when(limits.findAll()).thenReturn(List.of(
                limit(1, "PORTFOLIO", 10, "10000"),
                limit(2, "ACAO", 1, "500"),
                limit(3, "FII", 1, "100")));
        JsonNode result = check();
        assertThat(result.path("status").asText()).isEqualTo("BREACHED");
        assertThat(result.path("items").findValuesAsText("var_amount"))
                .containsExactly("2500.0", "600.0", "90.0");
        assertThat(result.path("items").findValuesAsText("status"))
                .containsExactly("OK", "BREACHED", "WARNING");
    }

    @Test
    void aClassMissingFromThePortfolioUsesNothing() throws Exception {
        when(limits.findAll()).thenReturn(List.of(limit(1, "CRI", 1, "100")));
        JsonNode item = check().path("items").path(0);
        assertThat(item.path("status").asText()).isEqualTo("OK");
        assertThat(item.path("usage").decimalValue()).isZero();
    }

    @Test
    void withoutLimitsSaysSoAndKeepsTheReport() throws Exception {
        when(limits.findAll()).thenReturn(List.of());
        JsonNode result = json.readTree(monitor.addTo(REPORT.getBytes(StandardCharsets.UTF_8), "A"));
        assertThat(result.path("limits").toString())
                .isEqualTo("{\"status\":\"NO_LIMITS\",\"items\":[],\"recorded\":false}");
        ((com.fasterxml.jackson.databind.node.ObjectNode) result).remove("limits");
        assertThat(result).isEqualTo(json.readTree(REPORT));
    }

    @Test
    void databaseFailureNeverLooksLikeARespectedLimit() throws Exception {
        when(limits.findAll()).thenThrow(new DataAccessResourceFailureException("fora do ar"));
        assertThat(check().toString())
                .isEqualTo("{\"status\":\"UNAVAILABLE\",\"items\":[],\"recorded\":false}");
    }

    @Test
    void savesOnlyWithAPortfolioName() throws Exception {
        when(limits.findAll()).thenReturn(List.of(limit(1, "PORTFOLIO", 1, "1000")));
        byte[] report = REPORT.getBytes(StandardCharsets.UTF_8);
        assertThat(json.readTree(monitor.addTo(report, null)).at("/limits/recorded").asBoolean())
                .isFalse();
        verify(checks, never()).save(any(), any());
        assertThat(check().path("recorded").asBoolean()).isTrue();
        verify(checks).save(eq("A"), any());
    }

    @Test
    void aFailureToSaveKeepsTheAlert() throws Exception {
        when(limits.findAll()).thenReturn(List.of(limit(1, "PORTFOLIO", 1, "100")));
        doThrow(new DataAccessResourceFailureException("disco")).when(checks).save(any(), any());
        assertThat(check().path("status").asText()).isEqualTo("BREACHED");
        assertThat(check().path("recorded").asBoolean()).isFalse();
    }

    @Test
    void aVarThatCannotBeFoundIsNotTreatedAsZero() throws Exception {
        when(limits.findAll()).thenReturn(List.of(
                limit(1, "PORTFOLIO", 1, "100"), limit(2, "ACAO", 10, "100")));
        assertThat(check().path("status").asText()).isEqualTo("UNAVAILABLE");
    }

    @Test
    void refusesAResultThatIsNotAReport() {
        assertThatThrownBy(() -> monitor.addTo("[]".getBytes(StandardCharsets.UTF_8), "A"))
                .isInstanceOf(IOException.class);
    }

    private JsonNode check() throws Exception {
        return json.readTree(monitor.addTo(REPORT.getBytes(StandardCharsets.UTF_8), "A")).path("limits");
    }

    private static VarLimit limit(long id, String scope, int horizonDays, String amount) {
        return new VarLimit(id, scope, "historical", new BigDecimal("0.99"), horizonDays,
                new BigDecimal(amount), new BigDecimal("0.800"), OffsetDateTime.now());
    }
}
