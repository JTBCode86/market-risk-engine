package br.com.marketrisk.limit;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Optional;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.jdbc.core.simple.JdbcClient.StatementSpec;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.stereotype.Repository;

@Repository
class LimitRepository {

    private final JdbcClient jdbc;

    LimitRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    List<VarLimit> findAll() {
        return jdbc.sql("select * from var_limit order by id").query(LimitRepository::map).list();
    }

    Optional<VarLimit> find(long id) {
        return jdbc.sql("select * from var_limit where id = :id").param("id", id)
                .query(LimitRepository::map).optional();
    }

    /** Devolve o id do novo limite. */
    long insert(LimitRequest limit) {
        var key = new GeneratedKeyHolder();
        bind(jdbc.sql("""
                insert into var_limit
                    (scope, method, confidence, horizon_days, amount, warning_pct, updated_at)
                values
                    (:scope, :method, :confidence, :horizonDays, :amount, :warningPct, :updatedAt)
                """), limit).update(key, "id");
        return key.getKeyAs(Long.class);
    }

    /** Falso se o limite nao existe. */
    boolean update(long id, LimitRequest limit) {
        return bind(jdbc.sql("""
                update var_limit
                set scope = :scope, method = :method, confidence = :confidence,
                    horizon_days = :horizonDays, amount = :amount, warning_pct = :warningPct,
                    updated_at = :updatedAt
                where id = :id
                """).param("id", id), limit).update() == 1;
    }

    /** Falso se o limite nao existe. */
    boolean delete(long id) {
        return jdbc.sql("delete from var_limit where id = :id").param("id", id).update() == 1;
    }

    private static StatementSpec bind(StatementSpec statement, LimitRequest limit) {
        return statement
                .param("scope", limit.scope())
                .param("method", limit.method())
                .param("confidence", limit.confidence())
                .param("horizonDays", limit.horizonDays())
                .param("amount", limit.amount())
                .param("warningPct", limit.warningPct())
                .param("updatedAt", OffsetDateTime.now(ZoneOffset.UTC));
    }

    private static VarLimit map(ResultSet row, int number) throws SQLException {
        return new VarLimit(
                row.getLong("id"),
                row.getString("scope"),
                row.getString("method"),
                row.getBigDecimal("confidence"),
                row.getInt("horizon_days"),
                row.getBigDecimal("amount"),
                row.getBigDecimal("warning_pct"),
                row.getObject("updated_at", OffsetDateTime.class));
    }
}
