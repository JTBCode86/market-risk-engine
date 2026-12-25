package br.com.marketrisk.limit;

import com.fasterxml.jackson.databind.JsonMappingException;
import java.net.URI;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.transaction.TransactionException;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;

/** Cadastro de limites de VaR. Os erros seguem o formato do engine: {"detail": ...}. */
@RestController
@RequestMapping("/api/limits")
public class LimitController {

    private static final Logger log = LoggerFactory.getLogger(LimitController.class);

    private final LimitRepository limits;
    private final LimitCheckRepository checks;

    LimitController(LimitRepository limits, LimitCheckRepository checks) {
        this.limits = limits;
        this.checks = checks;
    }

    @GetMapping
    public List<VarLimit> list() {
        return limits.findAll();
    }

    @GetMapping("/{id}")
    public VarLimit get(@PathVariable long id) {
        return limits.find(id).orElseThrow(LimitNotFoundException::new);
    }

    /** Consumo gravado a cada calculo do VaR feito com o nome da carteira. */
    @GetMapping("/history")
    public List<LimitCheck> history(@RequestParam String portfolio) {
        return checks.find(portfolio);
    }

    /** Nomes das carteiras que tem historico. */
    @GetMapping("/portfolios")
    public List<String> portfolios() {
        return checks.portfolios();
    }

    @PostMapping
    public ResponseEntity<VarLimit> create(@RequestBody LimitRequest request) {
        validate(request);
        long id = limits.insert(request);
        return ResponseEntity.created(URI.create("/api/limits/" + id)).body(get(id));
    }

    @PutMapping("/{id}")
    public VarLimit replace(@PathVariable long id, @RequestBody LimitRequest request) {
        validate(request);
        if (!limits.update(id, request)) {
            throw new LimitNotFoundException();
        }
        return get(id);
    }

    @DeleteMapping("/{id}")
    public ResponseEntity<Void> delete(@PathVariable long id) {
        if (!limits.delete(id)) {
            throw new LimitNotFoundException();
        }
        return ResponseEntity.noContent().build();
    }

    private static void validate(LimitRequest request) {
        List<String> problems = request.problems();
        if (!problems.isEmpty()) {
            throw new InvalidLimitException(problems);
        }
    }

    @ExceptionHandler
    ResponseEntity<Object> invalid(InvalidLimitException e) {
        return error(HttpStatus.UNPROCESSABLE_ENTITY, e.problems);
    }

    @ExceptionHandler
    ResponseEntity<Object> unreadable(HttpMessageNotReadableException e) {
        String field = e.getCause() instanceof JsonMappingException cause
                ? cause.getPath().stream().map(JsonMappingException.Reference::getFieldName)
                        .collect(Collectors.joining("."))
                : "";
        return error(HttpStatus.UNPROCESSABLE_ENTITY, List.of(
                field.isEmpty()
                        ? "corpo invalido: envie um JSON com os campos do limite"
                        : field + ": campo desconhecido ou valor invalido"));
    }

    @ExceptionHandler({LimitNotFoundException.class, MethodArgumentTypeMismatchException.class})
    ResponseEntity<Object> notFound() {
        return error(HttpStatus.NOT_FOUND, "limite nao encontrado");
    }

    @ExceptionHandler
    ResponseEntity<Object> duplicate(DuplicateKeyException e) {
        return error(HttpStatus.CONFLICT,
                "ja existe um limite para este scope, method, confidence e horizon_days");
    }

    @ExceptionHandler({DataAccessException.class, TransactionException.class})
    ResponseEntity<Object> databaseFailure(RuntimeException e) {
        log.error("Falha no banco de dados", e);
        return error(HttpStatus.SERVICE_UNAVAILABLE, "banco de dados indisponivel");
    }

    private static ResponseEntity<Object> error(HttpStatus status, Object detail) {
        return ResponseEntity.status(status).body(Map.of("detail", detail));
    }

    private static class LimitNotFoundException extends RuntimeException {
    }

    private static class InvalidLimitException extends RuntimeException {
        private final transient List<String> problems;

        InvalidLimitException(List<String> problems) {
            this.problems = problems;
        }
    }
}
