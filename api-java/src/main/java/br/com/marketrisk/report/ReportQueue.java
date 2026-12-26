package br.com.marketrisk.report;

import java.time.Duration;
import java.util.Optional;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import software.amazon.awssdk.services.sqs.SqsClient;
import software.amazon.awssdk.services.sqs.model.Message;

/**
 * Fila de pedidos no SQS. A mensagem leva so o id. Uma mensagem recebida fica escondida pelo tempo
 * definido na fila; se nao for apagada ate la, volta. Depois de tres vezes, o SQS a separa na fila
 * de falhas.
 */
@Component
public class ReportQueue {

    /** Espera por uma mensagem em cada consulta; menor que o limite do cliente (SqsConfig). */
    private static final int WAIT_SECONDS = 10;

    private final SqsClient sqs;
    private final String name;

    public ReportQueue(SqsClient sqs, @Value("${reports.queue}") String name) {
        this.sqs = sqs;
        this.name = name;
    }

    public void send(String id) {
        String url = url();
        sqs.sendMessage(request -> request.queueUrl(url).messageBody(id));
    }

    public Optional<Message> receive() {
        String url = url();
        return sqs.receiveMessage(request ->
                        request.queueUrl(url).maxNumberOfMessages(1).waitTimeSeconds(WAIT_SECONDS))
                .messages().stream().findFirst();
    }

    public void delete(Message message) {
        String url = url();
        sqs.deleteMessage(request -> request.queueUrl(url).receiptHandle(message.receiptHandle()));
    }

    /** A mensagem volta a fila depois de {@code delay}. */
    public void release(Message message, Duration delay) {
        String url = url();
        sqs.changeMessageVisibility(request -> request.queueUrl(url)
                .receiptHandle(message.receiptHandle())
                .visibilityTimeout((int) delay.toSeconds()));
    }

    private String url() {
        return sqs.getQueueUrl(request -> request.queueName(name)).queueUrl();
    }
}
