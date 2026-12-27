package br.com.marketrisk.saved;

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
public class SavedPortfolioRepository {

    private final JdbcClient jdbc;

    SavedPortfolioRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    /** Em ordem alfabetica. */
    public List<SavedPortfolio.Summary> findAll() {
        return jdbc.sql("select id, name, updated_at from saved_portfolio order by lower(name), id")
                .query((row, number) -> new SavedPortfolio.Summary(
                        row.getLong("id"), row.getString("name"), updatedAt(row)))
                .list();
    }

    public Optional<SavedPortfolio> find(long id) {
        return jdbc.sql("select * from saved_portfolio where id = :id").param("id", id)
                .query((row, number) -> new SavedPortfolio(
                        row.getLong("id"), row.getString("name"), row.getString("csv"),
                        row.getString("prices_csv"), row.getString("dividends_csv"),
                        updatedAt(row)))
                .optional();
    }

    /** Devolve o id da nova carteira; nome repetido causa DuplicateKeyException. */
    public long insert(String name, String csv, String pricesCsv, String dividendsCsv) {
        var key = new GeneratedKeyHolder();
        bind(jdbc.sql("""
                insert into saved_portfolio (name, csv, prices_csv, dividends_csv, updated_at)
                values (:name, :csv, :pricesCsv, :dividendsCsv, :updatedAt)
                """), name, csv, pricesCsv, dividendsCsv).update(key, "id");
        return key.getKeyAs(Long.class);
    }

    /** Falso se a carteira nao existe. */
    public boolean update(
            long id, String name, String csv, String pricesCsv, String dividendsCsv) {
        return bind(jdbc.sql("""
                update saved_portfolio
                set name = :name, csv = :csv, prices_csv = :pricesCsv,
                    dividends_csv = :dividendsCsv, updated_at = :updatedAt
                where id = :id
                """).param("id", id), name, csv, pricesCsv, dividendsCsv).update() == 1;
    }

    /** Falso se a carteira nao existe. */
    public boolean delete(long id) {
        return jdbc.sql("delete from saved_portfolio where id = :id").param("id", id).update() == 1;
    }

    private static StatementSpec bind(
            StatementSpec statement, String name, String csv, String pricesCsv,
            String dividendsCsv) {
        return statement
                .param("name", name)
                .param("csv", csv)
                .param("pricesCsv", pricesCsv)
                .param("dividendsCsv", dividendsCsv)
                .param("updatedAt", OffsetDateTime.now(ZoneOffset.UTC));
    }

    private static OffsetDateTime updatedAt(ResultSet row) throws SQLException {
        return row.getObject("updated_at", OffsetDateTime.class);
    }
}
