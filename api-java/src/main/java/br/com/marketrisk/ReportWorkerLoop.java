package br.com.marketrisk;

import java.time.Duration;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.SmartLifecycle;
import org.springframework.stereotype.Component;

/** Mantem o {@link ReportWorker} em uma thread propria, do inicio ao fim da aplicacao. */
@Component
@ConditionalOnProperty(name = "reports.worker", matchIfMissing = true)
class ReportWorkerLoop implements SmartLifecycle {

    private static final Duration PAUSE = Duration.ofSeconds(15);
    private static final Logger log = LoggerFactory.getLogger(ReportWorkerLoop.class);

    private final ReportWorker worker;
    private volatile Thread thread;

    ReportWorkerLoop(ReportWorker worker) {
        this.worker = worker;
    }

    @Override
    public void start() {
        // guardada antes de partir: a thread ja nasce perguntando se deve continuar
        thread = Thread.ofPlatform().daemon().name("report-worker").unstarted(this::run);
        thread.start();
    }

    private void run() {
        boolean working = true;
        while (isRunning()) {
            try {
                worker.poll();
                working = true;
            } catch (RuntimeException e) {
                // o LocalStack e opcional: sem ele, avisa uma vez e continua tentando
                if (working && isRunning()) {
                    log.warn("Fila de relatorios fora do ar: {}", e.getMessage());
                }
                working = false;
                pause();
            }
        }
    }

    private void pause() {
        try {
            Thread.sleep(PAUSE);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    @Override
    public void stop() {
        Thread stopping = thread;
        thread = null;
        if (stopping == null) {
            return;
        }
        stopping.interrupt();
        try {
            stopping.join(Duration.ofSeconds(5));
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    @Override
    public boolean isRunning() {
        return thread != null;
    }
}
