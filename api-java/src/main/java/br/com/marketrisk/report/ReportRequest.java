package br.com.marketrisk.report;

import java.time.Instant;

/** Um relatorio pedido e ainda nao pronto. {@code payload} e o JSON que o engine recebe. */
public record ReportRequest(
        String id,
        String portfolio,
        String format,
        String payload,
        Status status,
        int attempts,
        String error,
        Instant createdAt) {

    /** READY so aparece na API: nesse ponto o relatorio esta no S3, e o pedido nao existe mais. */
    public enum Status { QUEUED, RUNNING, FAILED, READY }

    public Report toReport() {
        return new Report(id, portfolio, format, null, createdAt, status, error, null);
    }
}
