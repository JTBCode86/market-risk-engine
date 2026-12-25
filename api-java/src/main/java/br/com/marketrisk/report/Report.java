package br.com.marketrisk.report;

import com.fasterxml.jackson.annotation.JsonIgnore;
import com.fasterxml.jackson.annotation.JsonProperty;
import java.time.Instant;
import java.util.Map;

/** Um relatorio guardado. A chave no S3 fica fora do JSON. */
public record Report(
        String id,
        String portfolio,
        String format,
        long size,
        @JsonProperty("created_at") Instant createdAt,
        @JsonIgnore String key) {

    public static final Map<String, String> EXTENSIONS = Map.of("pdf", "pdf", "excel", "xlsx");

    static final Map<String, String> CONTENT_TYPES = Map.of(
            "pdf", "application/pdf",
            "excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");

    public String contentType() {
        return CONTENT_TYPES.get(format);
    }

    public String fileName() {
        return portfolio + "." + EXTENSIONS.get(format);
    }
}
