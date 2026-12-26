package br.com.marketrisk.report;

import java.net.URLDecoder;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.Comparator;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import software.amazon.awssdk.core.sync.RequestBody;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.S3Object;

/**
 * Guarda os relatorios em um bucket do S3. O bucket e o unico registro dos prontos: a chave
 * {@code reports/<id>/<carteira>.<extensao>} traz tudo o que a lista mostra.
 */
@Component
public class ReportStore {

    private static final String PREFIX = "reports/";
    private static final Pattern ID = Pattern.compile("\\d{14,17}-[0-9a-f]{8}");
    private static final Pattern KEY =
            Pattern.compile(PREFIX + "(" + ID + ")/([^/]+)\\.(pdf|xlsx)");
    /** Com milissegundos, para manter a ordem de relatorios gerados no mesmo segundo. */
    private static final DateTimeFormatter TIME =
            DateTimeFormatter.ofPattern("yyyyMMddHHmmssSSS").withZone(ZoneOffset.UTC);

    private final S3Client s3;
    private final String bucket;

    public ReportStore(S3Client s3, @Value("${reports.bucket}") String bucket) {
        this.s3 = s3;
        this.bucket = bucket;
    }

    /** Falha com SdkException se o S3 ou o bucket nao responder. */
    public void requireAvailable() {
        s3.headBucket(request -> request.bucket(bucket));
    }

    /** Em ordem de criacao. */
    public static String newId() {
        return TIME.format(Instant.now()) + "-" + UUID.randomUUID().toString().substring(0, 8);
    }

    /** Guardar de novo com o mesmo id troca o arquivo. */
    public void save(String id, String portfolio, String format, byte[] content) {
        // o nome e livre: codificado, uma barra nele nao vira outra pasta
        String name = URLEncoder.encode(portfolio, StandardCharsets.UTF_8);
        String key = PREFIX + id + "/" + name + "." + Report.EXTENSIONS.get(format);
        String type = Report.CONTENT_TYPES.get(format);
        s3.putObject(request -> request.bucket(bucket).key(key).contentType(type),
                RequestBody.fromBytes(content));
    }

    /** Do mais novo para o mais antigo. */
    public List<Report> list() {
        return search(PREFIX);
    }

    public Optional<Report> find(String id) {
        return ID.matcher(id).matches()
                ? search(PREFIX + id + "/").stream().findFirst()
                : Optional.empty();
    }

    public byte[] read(Report report) {
        return s3.getObjectAsBytes(request -> request.bucket(bucket).key(report.key())).asByteArray();
    }

    public void delete(Report report) {
        s3.deleteObject(request -> request.bucket(bucket).key(report.key()));
    }

    private List<Report> search(String prefix) {
        return s3.listObjectsV2Paginator(request -> request.bucket(bucket).prefix(prefix))
                .contents().stream()
                .map(ReportStore::parse)
                .flatMap(Optional::stream)
                .sorted(Comparator.comparing(Report::id).reversed())
                .toList();
    }

    /** Vazio para um arquivo que nao foi guardado por aqui. */
    private static Optional<Report> parse(S3Object object) {
        Matcher key = KEY.matcher(object.key());
        if (!key.matches()) {
            return Optional.empty();
        }
        return Optional.of(new Report(
                key.group(1),
                URLDecoder.decode(key.group(2), StandardCharsets.UTF_8),
                key.group(3).equals("pdf") ? "pdf" : "excel",
                object.size(),
                object.lastModified(),
                ReportRequest.Status.READY,
                null,
                object.key()));
    }
}
