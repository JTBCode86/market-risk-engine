package br.com.marketrisk;

import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.HttpStatusCodeException;
import org.springframework.web.client.RestClient;

/** Encaminha a validacao da carteira ao servico de calculo (engine-python). */
@RestController
@RequestMapping("/api/portfolio")
public class PortfolioController {

    private final RestClient engine;

    public PortfolioController(@Value("${engine.url}") String engineUrl) {
        this.engine = RestClient.builder().baseUrl(engineUrl).build();
    }

    @PostMapping("/validate")
    public ResponseEntity<String> validate(@RequestBody Map<String, String> payload) {
        try {
            String body = engine.post().uri("/portfolio/validate").body(payload)
                    .retrieve().body(String.class);
            return ResponseEntity.ok(body);
        } catch (HttpStatusCodeException e) {
            return ResponseEntity.status(e.getStatusCode()).body(e.getResponseBodyAsString());
        }
    }
}
