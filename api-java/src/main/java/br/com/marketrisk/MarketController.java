package br.com.marketrisk;

import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** Encaminha ao servico de calculo os pedidos sobre o mercado, que nao dependem de carteira. */
@RestController
@RequestMapping("/api/market")
public class MarketController {

    private final EngineClient engine;

    public MarketController(EngineClient engine) {
        this.engine = engine;
    }

    @GetMapping("/indicators")
    public ResponseEntity<byte[]> indicators() {
        return engine.getSlow("/market/indicators");
    }
}
