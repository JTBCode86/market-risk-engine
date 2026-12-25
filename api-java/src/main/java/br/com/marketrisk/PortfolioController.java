package br.com.marketrisk;

import br.com.marketrisk.limit.LimitMonitor;
import java.io.IOException;
import java.net.http.HttpClient;
import java.net.http.HttpConnectTimeoutException;
import java.net.http.HttpTimeoutException;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Map;
import java.util.concurrent.TimeoutException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.HttpStatusCodeException;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

/** Encaminha os pedidos sobre a carteira ao servico de calculo (engine-python). */
@RestController
@RequestMapping("/api/portfolio")
public class PortfolioController {

    private static final Logger log = LoggerFactory.getLogger(PortfolioController.class);
    private static final int MAX_NAME = 60;

    private final RestClient engine;
    /** Limite de resposta maior: menos a validacao, todos os calculos buscam dados em fontes externas. */
    private final RestClient varEngine;
    private final LimitMonitor limits;

    public PortfolioController(
            @Value("${engine.url}") String engineUrl,
            @Value("${engine.connect-timeout}") Duration connectTimeout,
            @Value("${engine.read-timeout}") Duration readTimeout,
            @Value("${engine.var-read-timeout}") Duration varReadTimeout,
            LimitMonitor limits) {
        var http = HttpClient.newBuilder().connectTimeout(connectTimeout).build();
        this.engine = client(http, engineUrl, readTimeout);
        this.varEngine = client(http, engineUrl, varReadTimeout);
        this.limits = limits;
    }

    private static RestClient client(HttpClient http, String engineUrl, Duration readTimeout) {
        var factory = new JdkClientHttpRequestFactory(http);
        factory.setReadTimeout(readTimeout);
        return RestClient.builder().baseUrl(engineUrl).requestFactory(factory).build();
    }

    @PostMapping("/validate")
    public ResponseEntity<byte[]> validate(@RequestBody Map<String, String> payload) {
        return call(engine, "/portfolio/validate", payload);
    }

    /**
     * O resultado do engine, mais a comparacao com os limites gravados. Com o campo opcional
     * {@code portfolio}, o consumo entra no historico dessa carteira.
     */
    @PostMapping("/var")
    public ResponseEntity<byte[]> valueAtRisk(@RequestBody Map<String, String> payload) {
        // o nome so interessa ao historico: o engine nao o conhece
        String name = payload.remove("portfolio");
        String portfolio = name == null || name.isBlank() ? null : name.strip();
        if (portfolio != null && portfolio.length() > MAX_NAME) {
            return error(HttpStatus.UNPROCESSABLE_ENTITY,
                    "portfolio: use um nome com ate " + MAX_NAME + " caracteres");
        }
        ResponseEntity<byte[]> report = call(varEngine, "/portfolio/var", payload);
        if (!report.getStatusCode().is2xxSuccessful()) {
            return report;
        }
        try {
            return ResponseEntity.status(report.getStatusCode())
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(limits.addTo(
                            report.getBody() == null ? new byte[0] : report.getBody(), portfolio));
        } catch (IOException e) {
            log.error("Resposta invalida do engine", e);
            return error(HttpStatus.BAD_GATEWAY, "resposta invalida do servico de calculo");
        }
    }

    @PostMapping("/backtest")
    public ResponseEntity<byte[]> backtest(@RequestBody Map<String, String> payload) {
        return call(varEngine, "/portfolio/backtest", payload);
    }

    @PostMapping("/stress")
    public ResponseEntity<byte[]> stress(@RequestBody Map<String, String> payload) {
        return call(varEngine, "/portfolio/stress", payload);
    }

    @PostMapping("/report/pdf")
    public ResponseEntity<byte[]> pdfReport(@RequestBody Map<String, String> payload) {
        return call(varEngine, "/portfolio/report/pdf", payload);
    }

    @PostMapping("/report/excel")
    public ResponseEntity<byte[]> excelReport(@RequestBody Map<String, String> payload) {
        return call(varEngine, "/portfolio/report/excel", payload);
    }

    private static ResponseEntity<byte[]> call(
            RestClient client, String path, Map<String, String> payload) {
        try {
            ResponseEntity<byte[]> response = client.post().uri(path).body(payload)
                    .retrieve().toEntity(byte[].class);
            return forward(response.getStatusCode(), response.getHeaders(), response.getBody());
        } catch (HttpStatusCodeException e) {
            return forward(e.getStatusCode(), e.getResponseHeaders(), e.getResponseBodyAsByteArray());
        } catch (ResourceAccessException e) {
            log.warn("Falha ao chamar o engine: {}", e.getMessage());
            return isReadTimeout(e)
                    ? error(HttpStatus.GATEWAY_TIMEOUT, "servico de calculo demorou para responder")
                    : error(HttpStatus.SERVICE_UNAVAILABLE, "servico de calculo indisponivel");
        }
    }

    /** Timeout de conexao nao conta: nesse caso o engine esta indisponivel, e nao lento. */
    private static boolean isReadTimeout(Throwable error) {
        for (Throwable t = error; t != null; t = t.getCause()) {
            if (t instanceof HttpConnectTimeoutException) {
                return false;
            }
            // o Spring usa TimeoutException dentro de um IOException; o JDK, HttpTimeoutException
            if (t instanceof TimeoutException || t instanceof HttpTimeoutException) {
                return true;
            }
        }
        return false;
    }

    /** Repassa os bytes, o Content-Type e o nome do arquivo sem converter, preservando os acentos. */
    private static ResponseEntity<byte[]> forward(
            HttpStatusCode status, HttpHeaders headers, byte[] body) {
        MediaType type = headers == null ? null : headers.getContentType();
        String file = headers == null ? null : headers.getFirst(HttpHeaders.CONTENT_DISPOSITION);
        var response = ResponseEntity.status(status)
                .contentType(type == null ? MediaType.APPLICATION_JSON : type);
        if (file != null) {
            response.header(HttpHeaders.CONTENT_DISPOSITION, file);
        }
        return response.body(body);
    }

    /** Mesmo formato de erro do engine (FastAPI): {"detail": "..."}. */
    private static ResponseEntity<byte[]> error(HttpStatus status, String detail) {
        return ResponseEntity.status(status)
                .contentType(MediaType.APPLICATION_JSON)
                .body("{\"detail\":\"%s\"}".formatted(detail).getBytes(StandardCharsets.UTF_8));
    }
}
