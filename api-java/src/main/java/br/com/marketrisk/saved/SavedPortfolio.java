package br.com.marketrisk.saved;

import com.fasterxml.jackson.databind.PropertyNamingStrategies.SnakeCaseStrategy;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.time.OffsetDateTime;

/** Carteira gravada, com os arquivos como foram enviados. */
@JsonNaming(SnakeCaseStrategy.class)
public record SavedPortfolio(
        long id, String name, String csv, String pricesCsv, String dividendsCsv,
        OffsetDateTime updatedAt) {

    /** O que a lista mostra, sem os arquivos. */
    @JsonNaming(SnakeCaseStrategy.class)
    public record Summary(long id, String name, OffsetDateTime updatedAt) {
    }
}
