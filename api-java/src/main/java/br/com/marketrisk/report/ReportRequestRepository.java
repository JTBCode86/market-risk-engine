package br.com.marketrisk.report;

import br.com.marketrisk.report.ReportRequest.Status;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** Pedidos de relatorio. O arquivo da carteira fica aqui, porque pode nao caber em uma mensagem. */
@Repository
public class ReportRequestRepository {

    private final JdbcClient jdbc;

    public ReportRequestRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    public ReportRequest insert(String id, String portfolio, String format, String payload) {
        Timestamp now = now();
        jdbc.sql("""
                insert into report_request
                    (id, portfolio, format, payload, status, attempts, created_at, updated_at)
                values (?, ?, ?, ?, 'QUEUED', 0, ?, ?)
                """)
                .params(id, portfolio, format, payload, now, now)
                .update();
        return find(id).orElseThrow();
    }

    public List<ReportRequest> findAll() {
        return jdbc.sql("select * from report_request").query(ReportRequestRepository::map).list();
    }

    public Optional<ReportRequest> find(String id) {
        return jdbc.sql("select * from report_request where id = ?")
                .param(id).query(ReportRequestRepository::map).optional();
    }

    /** Comeca uma tentativa; vazio se o pedido foi apagado ou ja falhou de vez. */
    public Optional<ReportRequest> start(String id) {
        int rows = jdbc.sql("""
                update report_request
                set status = 'RUNNING', attempts = attempts + 1, updated_at = ?
                where id = ? and status in ('QUEUED', 'RUNNING')
                """)
                .params(now(), id)
                .update();
        return rows == 0 ? Optional.empty() : find(id);
    }

    /** Volta para a fila, com o motivo da tentativa que falhou. */
    public void waitForRetry(String id, String error) {
        update(id, Status.QUEUED, error);
    }

    public void fail(String id, String error) {
        update(id, Status.FAILED, error);
    }

    private void update(String id, Status status, String error) {
        jdbc.sql("update report_request set status = ?, error = ?, updated_at = ? where id = ?")
                .params(status.name(), error, now(), id)
                .update();
    }

    /** Recomeca um pedido que falhou; falso se ele nao estiver nessa situacao. */
    public boolean restart(String id) {
        return jdbc.sql("""
                update report_request
                set status = 'QUEUED', attempts = 0, error = null, updated_at = ?
                where id = ? and status = 'FAILED'
                """)
                .params(now(), id)
                .update() > 0;
    }

    /** Pedidos em andamento sem nenhuma mudanca desde {@code limit}. */
    public List<ReportRequest> findStuck(Instant limit) {
        return jdbc.sql("""
                select * from report_request
                where status in ('QUEUED', 'RUNNING') and updated_at < ? order by id
                """)
                .param(Timestamp.from(limit)).query(ReportRequestRepository::map).list();
    }

    public boolean delete(String id) {
        return jdbc.sql("delete from report_request where id = ?").param(id).update() > 0;
    }

    private static Timestamp now() {
        return Timestamp.from(Instant.now());
    }

    private static ReportRequest map(ResultSet row, int index) throws SQLException {
        return new ReportRequest(
                row.getString("id"),
                row.getString("portfolio"),
                row.getString("format"),
                row.getString("payload"),
                Status.valueOf(row.getString("status")),
                row.getInt("attempts"),
                row.getString("error"),
                row.getTimestamp("created_at").toInstant());
    }
}
