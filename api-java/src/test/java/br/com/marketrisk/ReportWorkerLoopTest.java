package br.com.marketrisk;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.timeout;
import static org.mockito.Mockito.verify;

import org.junit.jupiter.api.Test;

class ReportWorkerLoopTest {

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
