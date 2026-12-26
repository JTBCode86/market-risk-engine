package br.com.marketrisk;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import br.com.marketrisk.report.ReportStore;
import com.jayway.jsonpath.JsonPath;
import java.time.Instant;
import java.util.Map;
import java.util.TreeMap;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.json.MappingJackson2HttpMessageConverter;
import org.springframework.http.converter.ByteArrayHttpMessageConverter;
import org.springframework.http.converter.json.Jackson2ObjectMapperBuilder;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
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

/** Usa um S3 em memoria; o de verdade (LocalStack) entra na verificacao das imagens. */
class ReportControllerTest {

    private static final byte[] FILE = {'%', 'P', 'D', 'F', 0, (byte) 0xff, (byte) 0x80};

    private final EngineClient engine = mock(EngineClient.class);
    private final MemoryS3 s3 = new MemoryS3();
    private MockMvc mvc;

    @BeforeEach
    void start() {
        when(engine.postSlow(any(), any())).thenReturn(ResponseEntity.ok(FILE));
        mvc = MockMvcBuilders
                .standaloneSetup(new ReportController(engine, new ReportStore(s3, "mre-reports")))
                .setMessageConverters(new ByteArrayHttpMessageConverter(),
                        new MappingJackson2HttpMessageConverter(Jackson2ObjectMapperBuilder.json().build()))
                .build();
    }

    @ParameterizedTest
    @ValueSource(strings = {"pdf", "excel"})
    void storesListsDownloadsAndDeletes(String format) throws Exception {
        String created = create(format, "Ações 1/2 + 50%")
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.portfolio").value("Ações 1/2 + 50%"))
                .andExpect(jsonPath("$.key").doesNotExist())
                .andReturn().getResponse().getContentAsString();
        verify(engine).postSlow("/portfolio/report/" + format, Map.of("csv", "x"));
        String url = "/api/reports/" + JsonPath.<String>read(created, "$.id");

        mvc.perform(get("/api/reports"))
                .andExpect(jsonPath("$.length()").value(1))
                .andExpect(jsonPath("$[0].portfolio").value("Ações 1/2 + 50%"))
                .andExpect(jsonPath("$[0].format").value(format))
                .andExpect(jsonPath("$[0].size").value(FILE.length))
                .andExpect(jsonPath("$[0].created_at").exists());
        mvc.perform(get(url + "/file"))
                .andExpect(status().isOk())
                .andExpect(header().string("Content-Disposition",
                        org.hamcrest.Matchers.startsWith("attachment;")))
                .andExpect(content().bytes(FILE));

        mvc.perform(delete(url)).andExpect(status().isNoContent());
        assertThat(s3.files).isEmpty();
        mvc.perform(delete(url)).andExpect(status().isNotFound());
        mvc.perform(get(url + "/file")).andExpect(status().isNotFound());
    }

    @Test
    void listsTheNewestFirstAndIgnoresOtherFiles() throws Exception {
        s3.files.put("reports/20260101000000-aaaaaaaa/velho.pdf", FILE);
        s3.files.put("reports/20260201000000-aaaaaaaa/novo.xlsx", FILE);
        s3.files.put("reports/outro.txt", FILE);
        mvc.perform(get("/api/reports"))
                .andExpect(jsonPath("$[*].portfolio", org.hamcrest.Matchers.contains("novo", "velho")));
    }

    @Test
    void keepsTheOrderOfReportsFromTheSameSecond() throws Exception {
        for (int i = 0; i < 8; i++) {
            create("pdf", "r" + i).andExpect(status().isCreated());
            Thread.sleep(2);
        }
        mvc.perform(get("/api/reports"))
                .andExpect(jsonPath("$[*].portfolio", org.hamcrest.Matchers.contains(
                        "r7", "r6", "r5", "r4", "r3", "r2", "r1", "r0")));
    }

    @Test
    void anUnnamedPortfolioIsStored() throws Exception {
        create("pdf", " ").andExpect(jsonPath("$.portfolio").value("Sem nome"));
    }

    @Test
    void rejectsBadRequestsBeforeCalculating() throws Exception {
        create("word", "x").andExpect(status().isUnprocessableEntity());
        create("pdf", "a".repeat(61)).andExpect(status().isUnprocessableEntity());
        verify(engine, never()).postSlow(any(), any());
    }

    @Test
    void forwardsTheEngineErrorAndStoresNothing() throws Exception {
        when(engine.postSlow(any(), any()))
                .thenReturn(EngineClient.error(HttpStatus.BAD_GATEWAY, "sem precos"));
        create("pdf", "x")
                .andExpect(status().isBadGateway())
                .andExpect(jsonPath("$.detail").value("sem precos"));
        assertThat(s3.files).isEmpty();
    }

    @Test
    void withoutStorageNothingIsCalculated() throws Exception {
        s3.down = true;
        create("pdf", "x")
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.detail").value("armazenamento de relatorios indisponivel"));
        verify(engine, never()).postSlow(any(), any());
        mvc.perform(get("/api/reports")).andExpect(status().isServiceUnavailable());
    }

    @Test
    void anIdCannotReachOtherFiles() throws Exception {
        s3.files.put("reports/20260101000000-aaaaaaaa/a.pdf", FILE);
        mvc.perform(get("/api/reports/2026/file")).andExpect(status().isNotFound());
        mvc.perform(delete("/api/reports/20260101000000")).andExpect(status().isNotFound());
        assertThat(s3.files).hasSize(1);
    }

    private ResultActions create(String format, String portfolio) throws Exception {
        return mvc.perform(post("/api/reports")
                .contentType(MediaType.APPLICATION_JSON)
                .content("{\"csv\":\"x\",\"format\":\"%s\",\"portfolio\":\"%s\"}"
                        .formatted(format, portfolio)));
    }

    private static class MemoryS3 implements S3Client {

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
}
