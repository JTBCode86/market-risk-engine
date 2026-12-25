package br.com.marketrisk.limit;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.annotation.JsonUnwrapped;
import java.time.OffsetDateTime;

/** Consumo de um limite em um calculo passado, com o valor que o limite tinha na epoca. */
public record LimitCheck(
        @JsonProperty("checked_at") OffsetDateTime checkedAt,
        @JsonUnwrapped LimitUsage usage) {
}
