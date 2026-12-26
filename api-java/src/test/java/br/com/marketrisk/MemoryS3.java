package br.com.marketrisk;

import java.time.Instant;
import java.util.Map;
import java.util.TreeMap;
import software.amazon.awssdk.core.ResponseBytes;
import software.amazon.awssdk.core.exception.SdkClientException;
import software.amazon.awssdk.core.sync.RequestBody;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.DeleteObjectRequest;
import software.amazon.awssdk.services.s3.model.DeleteObjectResponse;
import software.amazon.awssdk.services.s3.model.GetObjectRequest;
import software.amazon.awssdk.services.s3.model.GetObjectResponse;
import software.amazon.awssdk.services.s3.model.HeadBucketRequest;
import software.amazon.awssdk.services.s3.model.HeadBucketResponse;
import software.amazon.awssdk.services.s3.model.ListObjectsV2Request;
import software.amazon.awssdk.services.s3.model.ListObjectsV2Response;
import software.amazon.awssdk.services.s3.model.PutObjectRequest;
import software.amazon.awssdk.services.s3.model.PutObjectResponse;
import software.amazon.awssdk.services.s3.model.S3Object;

/** Um S3 em memoria; o de verdade (LocalStack) entra na verificacao das imagens. */
class MemoryS3 implements S3Client {

    final Map<String, byte[]> files = new TreeMap<>();
    boolean down;

    private void check() {
        if (down) {
            throw SdkClientException.create("fora do ar");
        }
    }

    @Override
    public HeadBucketResponse headBucket(HeadBucketRequest request) {
        check();
        return HeadBucketResponse.builder().build();
    }

    @Override
    public PutObjectResponse putObject(PutObjectRequest request, RequestBody body) {
        check();
        try (var stream = body.contentStreamProvider().newStream()) {
            files.put(request.key(), stream.readAllBytes());
        } catch (java.io.IOException e) {
            throw new java.io.UncheckedIOException(e);
        }
        return PutObjectResponse.builder().build();
    }

    @Override
    public ListObjectsV2Response listObjectsV2(ListObjectsV2Request request) {
        check();
        return ListObjectsV2Response.builder().isTruncated(false)
                .contents(files.entrySet().stream()
                        .filter(file -> file.getKey().startsWith(request.prefix()))
                        .map(file -> S3Object.builder().key(file.getKey())
                                .size((long) file.getValue().length)
                                .lastModified(Instant.EPOCH).build())
                        .toList())
                .build();
    }

    @Override
    public ResponseBytes<GetObjectResponse> getObjectAsBytes(GetObjectRequest request) {
        check();
        return ResponseBytes.fromByteArray(
                GetObjectResponse.builder().build(), files.get(request.key()));
    }

    @Override
    public DeleteObjectResponse deleteObject(DeleteObjectRequest request) {
        check();
        files.remove(request.key());
        return DeleteObjectResponse.builder().build();
    }

    @Override
    public String serviceName() {
        return "s3";
    }

    @Override
    public void close() {
    }
}
