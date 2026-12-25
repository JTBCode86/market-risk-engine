package br.com.marketrisk.limit;

import com.fasterxml.jackson.databind.PropertyNamingStrategies.SnakeCaseStrategy;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.math.BigDecimal;
import java.math.MathContext;

/**
 * Quanto de um limite o VaR calculado consome.
 *
 * @param usage VaR dividido pelo limite: 0.8 e 80%, e acima de 1 o limite foi estourado
 */
@JsonNaming(SnakeCaseStrategy.class)
public record LimitUsage(
        long limitId,
        String scope,
        String method,
        BigDecimal confidence,
        int horizonDays,
        BigDecimal varAmount,
        BigDecimal limitAmount,
        BigDecimal warningPct,
        BigDecimal usage,
        Status status) {

    /** Em ordem de gravidade. */
    public enum Status { OK, WARNING, BREACHED }

    static LimitUsage of(VarLimit limit, BigDecimal var) {
        return new LimitUsage(
                limit.id(), limit.scope(), limit.method(), limit.confidence(), limit.horizonDays(),
                var, limit.amount(), limit.warningPct(),
                var.divide(limit.amount(), MathContext.DECIMAL64),
                status(limit, var));
    }

    /** Um VaR igual ao limite ainda cabe nele: so estoura acima. */
    private static Status status(VarLimit limit, BigDecimal var) {
        if (var.compareTo(limit.amount()) > 0) {
            return Status.BREACHED;
        }
        return var.compareTo(limit.amount().multiply(limit.warningPct())) >= 0
                ? Status.WARNING : Status.OK;
    }
}
