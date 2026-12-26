package br.com.marketrisk;

import br.com.marketrisk.report.ReportQueue;
import br.com.marketrisk.report.ReportRequest;
import br.com.marketrisk.report.ReportRequestRepository;
import br.com.marketrisk.report.ReportStore;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import java.util.stream.StreamSupport;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Component;
import software.amazon.awssdk.core.exception.SdkException;
import software.amazon.awssdk.services.sqs.model.Message;

/**
 * Gera os relatorios pedidos, um de cada vez. Uma falha passageira e tentada de novo; a mesma
 * mensagem pode chegar mais de uma vez, e repetir so regrava o mesmo arquivo.
 */
@Component
class ReportWorker {

    /** O mesmo numero de vezes que a fila entrega uma mensagem antes de separa-la. */
    static final int MAX_ATTEMPTS = 3;
    /** Maior que o tempo em que a fila esconde uma mensagem: antes disso, ela ainda pode voltar. */
    static final Duration STUCK_AFTER = Duration.ofMinutes(4);
    private static final Duration RETRY_DELAY = Duration.ofSeconds(10);

    private static final Logger log = LoggerFactory.getLogger(ReportWorker.class);

    private final EngineClient engine;
    private final ReportQueue queue;
    private final ReportRequestRepository requests;
    private final ReportStore store;
    private final ObjectMapper json;

    ReportWorker(EngineClient engine, ReportQueue queue, ReportRequestRepository requests,
            ReportStore store, ObjectMapper json) {
        this.engine = engine;
        this.queue = queue;
        this.requests = requests;
        this.store = store;
        this.json = json;
    }

    /** Espera um pedido por alguns segundos e o atende. */
    void poll() {
        queue.receive().ifPresentOrElse(this::handle, () -> recover(Instant.now()));
    }

    private void handle(Message message) {
        ReportRequest request = requests.start(message.body()).orElse(null);
        if (request == null) {
            // apagado enquanto esperava, ou ja encerrado
            queue.delete(message);
            return;
        }
        ResponseEntity<byte[]> file =
                engine.postSlow("/portfolio/report/" + request.format(), payload(request));
        if (file.getStatusCode().is4xxClientError()) {
            // o problema esta na carteira: tentar de novo daria no mesmo
            requests.fail(request.id(), detail(file.getBody()));
            queue.delete(message);
            return;
        }
        if (!file.getStatusCode().is2xxSuccessful()) {
            retry(message, request, detail(file.getBody()));
            return;
        }
        // apagado durante o calculo: nao guarda
        if (requests.find(request.id()).isPresent()) {
            try {
                store.save(request.id(), request.portfolio(), request.format(), file.getBody());
            } catch (SdkException e) {
                log.warn("Falha ao guardar o relatorio {}: {}", request.id(), e.getMessage());
                retry(message, request, "armazenamento de relatorios indisponivel");
                return;
            }
            requests.delete(request.id());
        }
        queue.delete(message);
    }

    private void retry(Message message, ReportRequest request, String error) {
        log.warn("Relatorio {}: tentativa {} falhou: {}", request.id(), request.attempts(), error);
        if (request.attempts() >= MAX_ATTEMPTS) {
            requests.fail(request.id(), error);
            // de volta sem espera: como ja foi entregue tres vezes, a fila a separa
            queue.release(message, Duration.ZERO);
        } else {
            requests.waitForRetry(request.id(), error);
            queue.release(message, RETRY_DELAY.multipliedBy(request.attempts()));
        }
    }

    /** Reenvia os pedidos cuja mensagem se perdeu: o LocalStack esquece a fila ao reiniciar. */
    void recover(Instant now) {
        for (ReportRequest request : requests.findStuck(now.minus(STUCK_AFTER))) {
            if (request.attempts() >= MAX_ATTEMPTS) {
                requests.fail(request.id(), "a geracao foi interrompida varias vezes");
            } else {
                log.info("Reenviando o pedido de relatorio {}", request.id());
                requests.waitForRetry(request.id(), request.error());
                queue.send(request.id());
            }
        }
    }

    private Map<String, String> payload(ReportRequest request) {
        try {
            return json.readValue(request.payload(), new TypeReference<>() { });
        } catch (JsonProcessingException e) {
            throw new IllegalStateException("pedido " + request.id() + " ilegivel", e);
        }
    }

    /** O {@code detail} do engine: um texto ou uma lista. */
    private String detail(byte[] body) {
        JsonNode detail;
        try {
            detail = json.readTree(body).path("detail");
        } catch (IOException | IllegalArgumentException e) {
            return "erro no servico de calculo";
        }
        List<JsonNode> items = detail.isArray()
                ? StreamSupport.stream(detail.spliterator(), false).toList()
                : List.of(detail);
        String text = items.stream()
                .map(item -> item.isTextual() ? item.asText() : item.path("msg").asText())
                .filter(item -> !item.isBlank())
                .collect(Collectors.joining("\n"));
        return text.isBlank() ? "erro no servico de calculo" : text;
    }
}
