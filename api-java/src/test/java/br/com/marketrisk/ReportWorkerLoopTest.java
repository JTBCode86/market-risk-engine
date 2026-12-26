package br.com.marketrisk;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.timeout;
import static org.mockito.Mockito.verify;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;

class ReportWorkerLoopTest {

    /** Muitas vezes, porque o defeito que evita depende da ordem em que as threads andam. */
    @Test
    void alwaysStarts() {
        for (int i = 0; i < 2000; i++) {
            var polled = new CountDownLatch(1);
            ReportWorker worker = new ReportWorker(null, null, null, null, null) {
                @Override
                void poll() {
                    polled.countDown();
                    throw new IllegalStateException("fora do ar");
                }
            };
            var loop = new ReportWorkerLoop(worker);
            loop.start();
            assertThat(wait(polled)).as("partida %d", i).isTrue();
            loop.stop();
        }
    }

    private static boolean wait(CountDownLatch latch) {
        try {
            return latch.await(5, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            throw new IllegalStateException(e);
        }
    }

    @Test
    void keepsPollingUntilItStops() {
        ReportWorker worker = mock(ReportWorker.class);
        doAnswer(call -> {
            Thread.sleep(5);
            return null;
        }).when(worker).poll();
        var loop = new ReportWorkerLoop(worker);
        loop.start();
        verify(worker, timeout(2000).atLeast(3)).poll();
        loop.stop();
        assertThat(loop.isRunning()).isFalse();
    }

    @Test
    void stoppingNeverHangs() {
        var loop = new ReportWorkerLoop(mock(ReportWorker.class));
        loop.stop();
        assertThat(loop.isRunning()).isFalse();
        loop.start();
        // quem encerra a aplicacao foi interrompido: sai logo, e o aviso continua valendo
        Thread.currentThread().interrupt();
        loop.stop();
        assertThat(Thread.interrupted()).isTrue();
        assertThat(loop.isRunning()).isFalse();
    }

    @Test
    void aFailureDoesNotStopItAndThePauseEndsWithTheApplication() {
        ReportWorker worker = mock(ReportWorker.class);
        doThrow(new IllegalStateException("fora do ar")).when(worker).poll();
        var loop = new ReportWorkerLoop(worker);
        loop.start();
        verify(worker, timeout(2000)).poll();
        assertThat(loop.isRunning()).isTrue();
        long start = System.nanoTime();
        loop.stop();
        assertThat(System.nanoTime() - start).isLessThan(3_000_000_000L);
    }
}
