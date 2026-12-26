package br.com.marketrisk;

import br.com.marketrisk.report.Report;
import br.com.marketrisk.report.ReportQueue;
import br.com.marketrisk.report.ReportRequest;
import br.com.marketrisk.report.ReportRequestRepository;
import br.com.marketrisk.report.ReportStore;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.charset.StandardCharsets;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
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

/** Relatorios: o pedido vai para uma fila, o {@link ReportWorker} gera e o arquivo fica no S3. */
@RestController
@RequestMapping("/api/reports")
public class ReportController {

    private static final Logger log = LoggerFactory.getLogger(ReportController.class);

    private final ReportStore store;
    private final ReportRequestRepository requests;
    private final ReportQueue queue;
    private final ObjectMapper json;

    public ReportController(ReportStore store, ReportRequestRepository requests, ReportQueue queue,
            ObjectMapper json) {
        this.store = store;
        this.requests = requests;
        this.queue = queue;
        this.json = json;
    }

    /** Os prontos e os que estao a caminho, do mais novo para o mais antigo. */
    @GetMapping
    public List<Report> list() {
        // os pedidos primeiro: um que fique pronto entre as duas consultas aparece nas duas, e nao
        // em nenhuma; o do S3 vale
        Map<String, Report> reports = new TreeMap<>(Comparator.reverseOrder());
        requests.findAll().forEach(request -> reports.put(request.id(), request.toReport()));
        store.list().forEach(report -> reports.put(report.id(), report));
        return List.copyOf(reports.values());
    }

    /**
     * Pede um relatorio e responde sem esperar por ele. O mesmo corpo do relatorio avulso, mais
     * {@code format} e, se quiser, {@code portfolio}.
     */
    @PostMapping
    public ResponseEntity<?> create(@RequestBody Map<String, String> payload)
            throws JsonProcessingException {
        String format = payload.remove("format");
        if (format == null || !Report.EXTENSIONS.containsKey(format)) {
            return EngineClient.error(HttpStatus.UNPROCESSABLE_ENTITY, "format: use pdf ou excel");
        }
        if (payload.get("csv") == null) {
            return EngineClient.error(HttpStatus.UNPROCESSABLE_ENTITY, "csv: envie a carteira");
        }
        String portfolio = PortfolioController.takeName(payload);
        if (PortfolioController.isTooLong(portfolio)) {
            return PortfolioController.nameTooLong();
        }
        // sem onde guardar, o calculo seria perdido
        store.requireAvailable();
        ReportRequest request = requests.insert(
                ReportStore.newId(), portfolio == null ? "Sem nome" : portfolio, format,
                json.writeValueAsString(payload));
        try {
            queue.send(request.id());
        } catch (SdkException e) {
            requests.delete(request.id());
            throw e;
        }
        return ResponseEntity.accepted().body(request.toReport());
    }

    /** Recomeca um relatorio que falhou. */
    @PostMapping("/{id}/retry")
    public ResponseEntity<?> retry(@PathVariable String id) {
        if (requests.find(id).isEmpty()) {
            return notFound();
        }
        if (!requests.restart(id)) {
            return EngineClient.error(HttpStatus.CONFLICT, "este relatorio nao falhou");
        }
        try {
            queue.send(id);
        } catch (SdkException e) {
            requests.fail(id, "fila de relatorios indisponivel");
            throw e;
        }
        return requests.find(id)
                .<ResponseEntity<?>>map(request -> ResponseEntity.accepted().body(request.toReport()))
                .orElseGet(ReportController::notFound);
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

    /** Apaga um relatorio pronto, ou desiste de um que esteja a caminho ou tenha falhado. */
    @DeleteMapping("/{id}")
    public ResponseEntity<byte[]> delete(@PathVariable String id) {
        boolean requested = requests.delete(id);
        var stored = store.find(id);
        stored.ifPresent(store::delete);
        return requested || stored.isPresent() ? ResponseEntity.noContent().build() : notFound();
    }

    @ExceptionHandler
    ResponseEntity<byte[]> awsFailure(SdkException e) {
        log.error("Falha no S3 ou no SQS", e);
        return EngineClient.error(
                HttpStatus.SERVICE_UNAVAILABLE, "armazenamento de relatorios indisponivel");
    }

    @ExceptionHandler
    ResponseEntity<byte[]> databaseFailure(DataAccessException e) {
        log.error("Falha no banco de dados", e);
        // 500: a tela so sugere ligar o LocalStack com 503
        return EngineClient.error(
                HttpStatus.INTERNAL_SERVER_ERROR, "banco de dados indisponivel");
    }

    private static ResponseEntity<byte[]> notFound() {
        return EngineClient.error(HttpStatus.NOT_FOUND, "relatorio nao encontrado");
    }
}
