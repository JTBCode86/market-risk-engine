package br.com.marketrisk;

import br.com.marketrisk.report.Report;
import br.com.marketrisk.report.ReportStore;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import software.amazon.awssdk.core.exception.SdkException;

/** Relatorios guardados no S3: gera pelo engine, lista, baixa e apaga. */
@RestController
@RequestMapping("/api/reports")
public class ReportController {

    private static final Logger log = LoggerFactory.getLogger(ReportController.class);

    private final EngineClient engine;
    private final ReportStore store;

    public ReportController(EngineClient engine, ReportStore store) {
        this.engine = engine;
        this.store = store;
    }

    @GetMapping
    public List<Report> list() {
        return store.list();
    }

    /** O mesmo corpo do relatorio avulso, mais {@code format} e, se quiser, {@code portfolio}. */
    @PostMapping
    public ResponseEntity<?> create(@RequestBody Map<String, String> payload) {
        String format = payload.remove("format");
        if (format == null || !Report.EXTENSIONS.containsKey(format)) {
            return EngineClient.error(HttpStatus.UNPROCESSABLE_ENTITY, "format: use pdf ou excel");
        }
        String portfolio = PortfolioController.takeName(payload);
        if (PortfolioController.isTooLong(portfolio)) {
            return PortfolioController.nameTooLong();
        }
        // o calculo demora e pode gastar a cota da EODHD: antes, confere se ha onde guardar
        store.requireAvailable();
        ResponseEntity<byte[]> file = engine.postSlow("/portfolio/report/" + format, payload);
        if (!file.getStatusCode().is2xxSuccessful()) {
            return file;
        }
        Report report = store.save(portfolio == null ? "Sem nome" : portfolio, format, file.getBody());
        return ResponseEntity.created(URI.create("/api/reports/" + report.id() + "/file")).body(report);
    }

    @GetMapping("/{id}/file")
    public ResponseEntity<byte[]> file(@PathVariable String id) {
        return store.find(id)
                .map(report -> ResponseEntity.ok()
                        .contentType(MediaType.parseMediaType(report.contentType()))
                        .header(HttpHeaders.CONTENT_DISPOSITION, ContentDisposition.attachment()
                                .filename(report.fileName(), StandardCharsets.UTF_8).build().toString())
                        .body(store.read(report)))
                .orElseGet(ReportController::notFound);
    }

    @DeleteMapping("/{id}")
    public ResponseEntity<byte[]> delete(@PathVariable String id) {
        return store.find(id)
                .map(report -> {
                    store.delete(report);
                    return ResponseEntity.noContent().<byte[]>build();
                })
                .orElseGet(ReportController::notFound);
    }

    @ExceptionHandler
    ResponseEntity<byte[]> storageFailure(SdkException e) {
        log.error("Falha no S3", e);
        return EngineClient.error(
                HttpStatus.SERVICE_UNAVAILABLE, "armazenamento de relatorios indisponivel");
    }

    private static ResponseEntity<byte[]> notFound() {
        return EngineClient.error(HttpStatus.NOT_FOUND, "relatorio nao encontrado");
    }
}
