package br.com.marketrisk;

import java.util.ArrayList;
import java.util.List;
import software.amazon.awssdk.core.exception.SdkClientException;
import software.amazon.awssdk.services.sqs.SqsClient;
import software.amazon.awssdk.services.sqs.model.ChangeMessageVisibilityRequest;
import software.amazon.awssdk.services.sqs.model.ChangeMessageVisibilityResponse;
import software.amazon.awssdk.services.sqs.model.DeleteMessageRequest;
import software.amazon.awssdk.services.sqs.model.DeleteMessageResponse;
import software.amazon.awssdk.services.sqs.model.GetQueueUrlRequest;
import software.amazon.awssdk.services.sqs.model.GetQueueUrlResponse;
import software.amazon.awssdk.services.sqs.model.Message;
import software.amazon.awssdk.services.sqs.model.ReceiveMessageRequest;
import software.amazon.awssdk.services.sqs.model.ReceiveMessageResponse;
import software.amazon.awssdk.services.sqs.model.SendMessageRequest;
import software.amazon.awssdk.services.sqs.model.SendMessageResponse;

/** Uma fila em memoria, sem espera: a mensagem liberada volta logo, e {@code delays} guarda o prazo. */
class MemorySqs implements SqsClient {

    final List<String> waiting = new ArrayList<>();
    /** Recebidas e ainda nao apagadas. */
    final List<String> hidden = new ArrayList<>();
    final List<Integer> delays = new ArrayList<>();
    boolean down;

    @Override
    public GetQueueUrlResponse getQueueUrl(GetQueueUrlRequest request) {
        if (down) {
            throw SdkClientException.create("fora do ar");
        }
        return GetQueueUrlResponse.builder().queueUrl("http://fila/" + request.queueName()).build();
    }

    @Override
    public SendMessageResponse sendMessage(SendMessageRequest request) {
        waiting.add(request.messageBody());
        return SendMessageResponse.builder().build();
    }

    @Override
    public ReceiveMessageResponse receiveMessage(ReceiveMessageRequest request) {
        if (waiting.isEmpty()) {
            return ReceiveMessageResponse.builder().build();
        }
        String body = waiting.removeFirst();
        hidden.add(body);
        return ReceiveMessageResponse.builder()
                .messages(Message.builder().body(body).receiptHandle(body).build()).build();
    }

    @Override
    public DeleteMessageResponse deleteMessage(DeleteMessageRequest request) {
        hidden.remove(request.receiptHandle());
        return DeleteMessageResponse.builder().build();
    }

    @Override
    public ChangeMessageVisibilityResponse changeMessageVisibility(
            ChangeMessageVisibilityRequest request) {
        hidden.remove(request.receiptHandle());
        waiting.add(request.receiptHandle());
        delays.add(request.visibilityTimeout());
        return ChangeMessageVisibilityResponse.builder().build();
    }

    @Override
    public String serviceName() {
        return "sqs";
    }

    @Override
    public void close() {
    }
}
