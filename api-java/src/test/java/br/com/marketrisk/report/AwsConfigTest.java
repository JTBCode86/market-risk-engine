package br.com.marketrisk.report;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import org.junit.jupiter.api.Test;

/** Com o endereco vazio, os clientes falam com a AWS de verdade. Nada e chamado aqui. */
class AwsConfigTest {

    private static final String LOCAL = "http://localhost:4566";

    @Test
    void s3UsesTheGivenAddressOrAws() {
        try (var local = new S3Config().s3(LOCAL, "sa-east-1");
                var aws = new S3Config().s3("", "sa-east-1")) {
            assertThat(local.serviceClientConfiguration().endpointOverride())
                    .contains(URI.create(LOCAL));
            assertThat(aws.serviceClientConfiguration().endpointOverride()).isEmpty();
        }
    }

    @Test
    void sqsUsesTheGivenAddressOrAws() {
        try (var local = new SqsConfig().sqs(LOCAL, "sa-east-1");
                var aws = new SqsConfig().sqs("", "sa-east-1")) {
            assertThat(local.serviceClientConfiguration().endpointOverride())
                    .contains(URI.create(LOCAL));
            assertThat(aws.serviceClientConfiguration().endpointOverride()).isEmpty();
        }
    }
}
