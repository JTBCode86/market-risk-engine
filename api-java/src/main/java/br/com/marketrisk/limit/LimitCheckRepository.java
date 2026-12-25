package br.com.marketrisk.limit;

import java.math.BigDecimal;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;

@Repository
class LimitCheckRepository {

    private static final int HISTORY_DAYS = 365;

    private final JdbcClient jdbc;

    LimitCheckRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    /** Grava todos os itens com a mesma hora, ou nenhum. */
    @Transactional
    void save(String portfolio, List<LimitUsage> items) {
        var now = OffsetDateTime.now(ZoneOffset.UTC);
        for (LimitUsage item : items) {
            jdbc.sql("""
                    insert into limit_check
                        (checked_at, portfolio, limit_id, scope, method, confidence, horizon_days,
                         var_amount, limit_amount, warning_pct)
                    values
                        (:checkedAt, :portfolio, :limitId, :scope, :method, :confidence,
                         :horizonDays, :varAmount, :limitAmount, :warningPct)
                    """)
                    .param("checkedAt", now)
                    .param("portfolio", portfolio)
                    .param("limitId", item.limitId())
                    .param("scope", item.scope())
                    .param("method", item.method())
                    .param("confidence", item.confidence())
                    .param("horizonDays", item.horizonDays())
                    .param("varAmount", item.varAmount().doubleValue())
                    .param("limitAmount", item.limitAmount())
                    .param("warningPct", item.warningPct())
                    .update();
        }
    }

    /** O ultimo ano da carteira, do mais antigo para o mais recente. */
    List<LimitCheck> find(String portfolio) {
        return jdbc.sql("""
                select * from limit_check
                where portfolio = :portfolio and checked_at >= :since
                order by checked_at, id
                """)
                .param("portfolio", portfolio)
                .param("since", OffsetDateTime.now(ZoneOffset.UTC).minusDays(HISTORY_DAYS))
                .query(LimitCheckRepository::map).list();
    }

    List<String> portfolios() {
        return jdbc.sql("select distinct portfolio from limit_check order by portfolio")
                .query(String.class).list();
    }

    private static LimitCheck map(ResultSet row, int number) throws SQLException {
        var checkedAt = row.getObject("checked_at", OffsetDateTime.class);
        var limit = new VarLimit(
                row.getLong("limit_id"),
                row.getString("scope"),
                row.getString("method"),
                row.getBigDecimal("confidence"),
                row.getInt("horizon_days"),
                row.getBigDecimal("limit_amount"),
                row.getBigDecimal("warning_pct"),
                checkedAt);
        return new LimitCheck(checkedAt,
                LimitUsage.of(limit, BigDecimal.valueOf(row.getDouble("var_amount"))));
    }
}
