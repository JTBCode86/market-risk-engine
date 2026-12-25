package br.com.marketrisk.report;

import java.net.URI;
import java.time.Duration;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import software.amazon.awssdk.http.urlconnection.UrlConnectionHttpClient;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.s3.S3Client;

/** Cliente do S3. Com {@code reports.s3-endpoint} vazio, usa a AWS de verdade. */
@Configuration
class S3Config {

    @Bean
    S3Client s3(
            @Value("${reports.s3-endpoint}") String endpoint,
            @Value("${reports.region}") String region) {
        var client = S3Client.builder()
                .region(Region.of(region))
                .httpClientBuilder(UrlConnectionHttpClient.builder()
                        .connectionTimeout(Duration.ofSeconds(2))
                        .socketTimeout(Duration.ofSeconds(10)))
                .overrideConfiguration(options -> options.apiCallTimeout(Duration.ofSeconds(15)));
        if (!endpoint.isBlank()) {
            // no LocalStack, o bucket vai no caminho, e nao no nome do servidor
            client.endpointOverride(URI.create(endpoint)).forcePathStyle(true);
        }
        return client.build();
    }
}
