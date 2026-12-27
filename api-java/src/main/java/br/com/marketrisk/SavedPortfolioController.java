package br.com.marketrisk;

import br.com.marketrisk.saved.SavedPortfolio;
import br.com.marketrisk.saved.SavedPortfolioRepository;
import java.net.URI;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Stream;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** Carteiras gravadas com nome, para abrir de novo sem reenviar o arquivo. */
@RestController
@RequestMapping("/api/portfolios")
public class SavedPortfolioController {

    private static final Logger log = LoggerFactory.getLogger(SavedPortfolioController.class);
    private static final int MAX_FILE = 5_000_000;

    private final EngineClient engine;
    private final SavedPortfolioRepository portfolios;

    public SavedPortfolioController(EngineClient engine, SavedPortfolioRepository portfolios) {
        this.engine = engine;
        this.portfolios = portfolios;
    }

    @GetMapping
    public List<SavedPortfolio.Summary> list() {
        return portfolios.findAll();
    }

    @GetMapping("/{id}")
    public ResponseEntity<?> get(@PathVariable long id) {
        var portfolio = portfolios.find(id);
        return portfolio.isPresent() ? ResponseEntity.ok(portfolio.get()) : notFound();
    }

    @PostMapping
    public ResponseEntity<?> create(@RequestBody Map<String, String> payload) {
        return save(payload, name -> {
            long id = portfolios.insert(
                    name, payload.get("csv"), payload.get("prices_csv"),
                    payload.get("dividends_csv"));
            return ResponseEntity.created(URI.create("/api/portfolios/" + id))
                    .body(portfolios.find(id).orElseThrow());
        });
    }

    @PutMapping("/{id}")
    public ResponseEntity<?> replace(
            @PathVariable long id, @RequestBody Map<String, String> payload) {
        return save(payload, name ->
                portfolios.update(
                        id, name, payload.get("csv"), payload.get("prices_csv"),
                        payload.get("dividends_csv"))
                        ? get(id)
                        : notFound());
    }

    @DeleteMapping("/{id}")
    public ResponseEntity<?> delete(@PathVariable long id) {
        return portfolios.delete(id) ? ResponseEntity.noContent().build() : notFound();
    }

    /** So grava o que o engine aceita: uma carteira gravada sempre abre. */
    private ResponseEntity<?> save(
            Map<String, String> payload, Function<String, ResponseEntity<?>> write) {
        String name = payload.get("name") == null ? "" : payload.get("name").strip();
        if (name.isEmpty() || PortfolioController.isTooLong(name)) {
            return EngineClient.error(HttpStatus.UNPROCESSABLE_ENTITY,
                    "name: use um nome com ate " + PortfolioController.MAX_NAME + " caracteres");
        }
        String csv = payload.get("csv");
        if (csv == null) {
            return EngineClient.error(HttpStatus.UNPROCESSABLE_ENTITY, "csv: envie a carteira");
        }
        if (Stream.of(csv, payload.get("prices_csv"), payload.get("dividends_csv"))
                .anyMatch(file -> file != null && file.length() > MAX_FILE)) {
            return EngineClient.error(HttpStatus.UNPROCESSABLE_ENTITY,
                    "arquivo grande demais para gravar: use ate 5 MB");
        }
        ResponseEntity<byte[]> check = engine.post("/portfolio/validate", Map.of("csv", csv));
        return check.getStatusCode().is2xxSuccessful() ? write.apply(name) : check;
    }

    @ExceptionHandler
    ResponseEntity<byte[]> duplicate(DuplicateKeyException e) {
        return EngineClient.error(HttpStatus.CONFLICT, "ja existe uma carteira com este nome");
    }

    @ExceptionHandler
    ResponseEntity<byte[]> databaseFailure(DataAccessException e) {
        log.error("Falha no banco de dados", e);
        return EngineClient.error(HttpStatus.SERVICE_UNAVAILABLE, "banco de dados indisponivel");
    }

    private static ResponseEntity<byte[]> notFound() {
        return EngineClient.error(HttpStatus.NOT_FOUND, "carteira nao encontrada");
    }
}
