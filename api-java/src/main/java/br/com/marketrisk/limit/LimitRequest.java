package br.com.marketrisk.limit;

import com.fasterxml.jackson.databind.PropertyNamingStrategies.SnakeCaseStrategy;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;

/**
 * Limite de VaR enviado pelo usuario, com os mesmos nomes e valores do resultado do VaR.
 *
 * @param scope PORTFOLIO (carteira inteira) ou uma classe de ativo
 * @param amount VaR maximo, em R$
 * @param warningPct parte do limite que ja pede atencao; 0.8 se nao for informada
 */
@JsonNaming(SnakeCaseStrategy.class)
public record LimitRequest(
        String scope,
        String method,
        BigDecimal confidence,
        Integer horizonDays,
        BigDecimal amount,
        BigDecimal warningPct) {

    private static final List<String> SCOPES = List.of(
            "PORTFOLIO", "ACAO", "FII", "OPCAO", "CRI", "CRA", "DEBENTURE", "RENDA_FIXA");
    private static final List<String> METHODS = List.of("historical", "parametric", "monte_carlo");
    private static final Set<Integer> HORIZONS = Set.of(1, 10);
    private static final BigDecimal DEFAULT_WARNING = new BigDecimal("0.8");
    private static final BigDecimal MAX_AMOUNT = new BigDecimal("1e15");

    public LimitRequest {
        warningPct = warningPct == null ? DEFAULT_WARNING : warningPct;
    }

    /** Todos os problemas de uma vez; vazia se o limite for valido. */
    List<String> problems() {
        List<String> problems = new ArrayList<>();
        if (scope == null || !SCOPES.contains(scope)) {
            problems.add("scope: use " + String.join(", ", SCOPES));
        }
        if (method == null || !METHODS.contains(method)) {
            problems.add("method: use " + String.join(", ", METHODS));
        }
        if (!equalTo(confidence, "0.95") && !equalTo(confidence, "0.99")) {
            problems.add("confidence: use 0.95 ou 0.99");
        }
        if (horizonDays == null || !HORIZONS.contains(horizonDays)) {
            problems.add("horizon_days: use 1 ou 10");
        }
        if (amount == null || amount.signum() <= 0 || amount.compareTo(MAX_AMOUNT) > 0
                || decimals(amount) > 2) {
            problems.add("amount: use um valor em R$ maior que zero, com ate 2 casas decimais");
        }
        if (warningPct.signum() <= 0 || warningPct.compareTo(BigDecimal.ONE) >= 0
                || decimals(warningPct) > 3) {
            problems.add("warning_pct: use um decimal entre 0 e 1, como 0.8 para 80%");
        }
        return problems;
    }

    private static boolean equalTo(BigDecimal value, String expected) {
        return value != null && value.compareTo(new BigDecimal(expected)) == 0;
    }

    private static int decimals(BigDecimal value) {
        return value.stripTrailingZeros().scale();
    }
}
