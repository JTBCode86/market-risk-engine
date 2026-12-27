package br.com.marketrisk;

import br.com.marketrisk.limit.LimitMonitor;
import java.io.IOException;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** Encaminha os pedidos sobre a carteira ao servico de calculo (engine-python). */
@RestController
@RequestMapping("/api/portfolio")
public class PortfolioController {

    private static final Logger log = LoggerFactory.getLogger(PortfolioController.class);
    static final int MAX_NAME = 60;

    private final EngineClient engine;
    private final LimitMonitor limits;

    public PortfolioController(EngineClient engine, LimitMonitor limits) {
        this.engine = engine;
        this.limits = limits;
    }

    @PostMapping("/validate")
    public ResponseEntity<byte[]> validate(@RequestBody Map<String, String> payload) {
        return engine.post("/portfolio/validate", payload);
    }

    /**
     * O resultado do engine, mais a comparacao com os limites gravados. Com o campo opcional
     * {@code portfolio}, o consumo entra no historico dessa carteira.
     */
    @PostMapping("/var")
    public ResponseEntity<byte[]> valueAtRisk(@RequestBody Map<String, String> payload) {
        String portfolio = takeName(payload);
        if (isTooLong(portfolio)) {
            return nameTooLong();
        }
        ResponseEntity<byte[]> report = engine.postSlow("/portfolio/var", payload);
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
            return EngineClient.error(HttpStatus.BAD_GATEWAY, "resposta invalida do servico de calculo");
        }
    }

    /** Tira o nome da carteira do pedido: o engine nao o conhece. Nulo se veio sem nome. */
    static String takeName(Map<String, String> payload) {
        String name = payload.remove("portfolio");
        return name == null || name.isBlank() ? null : name.strip();
    }

    static boolean isTooLong(String portfolio) {
        return portfolio != null && portfolio.length() > MAX_NAME;
    }

    static ResponseEntity<byte[]> nameTooLong() {
        return EngineClient.error(HttpStatus.UNPROCESSABLE_ENTITY,
                "portfolio: use um nome com ate " + MAX_NAME + " caracteres");
    }

    @PostMapping("/backtest")
    public ResponseEntity<byte[]> backtest(@RequestBody Map<String, String> payload) {
        return engine.postSlow("/portfolio/backtest", payload);
    }

    @PostMapping("/wealth")
    public ResponseEntity<byte[]> wealth(@RequestBody Map<String, String> payload) {
        return engine.postSlow("/portfolio/wealth", payload);
    }

    @PostMapping("/income")
    public ResponseEntity<byte[]> income(@RequestBody Map<String, String> payload) {
        return engine.postSlow("/portfolio/income", payload);
    }

    @PostMapping("/stress")
    public ResponseEntity<byte[]> stress(@RequestBody Map<String, String> payload) {
        return engine.postSlow("/portfolio/stress", payload);
    }

    @PostMapping("/report/pdf")
    public ResponseEntity<byte[]> pdfReport(@RequestBody Map<String, String> payload) {
        return engine.postSlow("/portfolio/report/pdf", payload);
    }

    @PostMapping("/report/excel")
    public ResponseEntity<byte[]> excelReport(@RequestBody Map<String, String> payload) {
        return engine.postSlow("/portfolio/report/excel", payload);
    }
}
