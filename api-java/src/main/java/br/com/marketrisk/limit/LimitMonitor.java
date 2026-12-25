package br.com.marketrisk.limit;

import br.com.marketrisk.limit.LimitUsage.Status;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.math.BigDecimal;
import java.util.Comparator;
import java.util.List;
import java.util.stream.StreamSupport;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/** Compara o resultado do VaR com os limites gravados. */
@Component
public class LimitMonitor {

    private static final Logger log = LoggerFactory.getLogger(LimitMonitor.class);

    private final LimitRepository limits;
    private final LimitCheckRepository checks;
    private final ObjectMapper json;

    LimitMonitor(LimitRepository limits, LimitCheckRepository checks, ObjectMapper json) {
        this.limits = limits;
        this.checks = checks;
        this.json = json;
    }

    /**
     * Acrescenta {@code limits} ao resultado do VaR: a pior situacao em {@code status} e um item
     * por limite. Uma falha aqui nao descarta o calculo: vira {@code UNAVAILABLE}, para que a
     * falta de alerta nunca pareca um limite respeitado.
     *
     * @param portfolio nome da carteira no historico; nulo para nao gravar ({@code recorded})
     */
    public byte[] addTo(byte[] varReport, String portfolio) throws IOException {
        if (!(json.readTree(varReport) instanceof ObjectNode report)) {
            throw new IOException("o resultado do VaR nao e um objeto JSON");
        }
        ObjectNode summary = report.putObject("limits");
        try {
            List<LimitUsage> items = limits.findAll().stream()
                    .map(limit -> LimitUsage.of(limit, amount(report, limit)))
                    .toList();
            summary.put("status", items.stream().map(LimitUsage::status)
                    .max(Comparator.naturalOrder()).map(Status::name).orElse("NO_LIMITS"));
            summary.set("items", json.valueToTree(items));
            summary.put("recorded", record(portfolio, items));
        } catch (RuntimeException e) {
            log.error("Falha ao comparar o VaR com os limites", e);
            summary.put("status", "UNAVAILABLE");
            summary.putArray("items");
            summary.put("recorded", false);
        }
        return json.writeValueAsBytes(report);
    }

    private boolean record(String portfolio, List<LimitUsage> items) {
        if (portfolio == null || items.isEmpty()) {
            return false;
        }
        try {
            checks.save(portfolio, items);
            return true;
        } catch (RuntimeException e) {
            log.error("Falha ao gravar o historico de limites", e);
            return false;
        }
    }

    private static BigDecimal amount(JsonNode report, VarLimit limit) {
        boolean whole = limit.scope().equals("PORTFOLIO");
        JsonNode results = report.path(whole ? "results" : "by_class");
        List<JsonNode> ofScope = StreamSupport.stream(results.spliterator(), false)
                .filter(r -> whole || r.path("asset_class").asText().equals(limit.scope()))
                .toList();
        // a carteira nao tem essa classe: nao ha o que perder nela
        if (!whole && ofScope.isEmpty() && results.isArray()) {
            return BigDecimal.ZERO;
        }
        return ofScope.stream()
                .filter(r -> r.path("method").asText().equals(limit.method()))
                .filter(r -> r.path("confidence").decimalValue().compareTo(limit.confidence()) == 0)
                .filter(r -> r.path("horizon_days").asInt() == limit.horizonDays())
                .map(r -> r.path("amount"))
                .filter(JsonNode::isNumber)
                .map(JsonNode::decimalValue)
                .findFirst()
                .orElseThrow(() -> new IllegalStateException("VaR sem resultado para " + limit));
    }
}
