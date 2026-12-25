package br.com.marketrisk.limit;

import com.fasterxml.jackson.databind.PropertyNamingStrategies.SnakeCaseStrategy;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.math.BigDecimal;
import java.time.OffsetDateTime;

/** Limite de VaR gravado. */
@JsonNaming(SnakeCaseStrategy.class)
public record VarLimit(
        long id,
        String scope,
        String method,
        BigDecimal confidence,
        int horizonDays,
        BigDecimal amount,
        BigDecimal warningPct,
        OffsetDateTime updatedAt) {
}
