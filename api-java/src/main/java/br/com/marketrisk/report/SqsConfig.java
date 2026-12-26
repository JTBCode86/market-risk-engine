package br.com.marketrisk.report;

import java.net.URI;
import java.time.Duration;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import software.amazon.awssdk.http.urlconnection.UrlConnectionHttpClient;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.sqs.SqsClient;

/** Cliente do SQS. Com {@code reports.sqs-endpoint} vazio, usa a AWS de verdade. */
@Configuration
class SqsConfig {

    @Bean
    SqsClient sqs(
            @Value("${reports.sqs-endpoint}") String endpoint,
            @Value("${reports.region}") String region) {
        var client = SqsClient.builder()
                .region(Region.of(region))
                // maiores que a espera por uma mensagem
                .httpClientBuilder(UrlConnectionHttpClient.builder()
                        .connectionTimeout(Duration.ofSeconds(2))
                        .socketTimeout(Duration.ofSeconds(15)))
                .overrideConfiguration(options -> options.apiCallTimeout(Duration.ofSeconds(20)));
        if (!endpoint.isBlank()) {
            client.endpointOverride(URI.create(endpoint));
        }
        return client.build();
    }
}
