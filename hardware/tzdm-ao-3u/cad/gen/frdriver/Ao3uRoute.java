import app.freerouting.autoroute.BatchAutorouter;
import app.freerouting.autoroute.BatchOptimizer;
import app.freerouting.board.BoardObserverAdaptor;
import app.freerouting.board.ItemIdentificationNumberGenerator;
import app.freerouting.board.RoutingBoard;
import app.freerouting.core.RoutingJob;
import app.freerouting.core.StoppableThread;
import app.freerouting.interactive.HeadlessBoardManager;
import app.freerouting.settings.RouterSettings;

import app.freerouting.core.scoring.BoardStatistics;

import java.io.FileInputStream;
import java.lang.reflect.Method;
import java.io.FileOutputStream;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicReference;

/**
 * Bounded freerouting 2.1.0 run. The stock CLI ignores max passes and the job timeout
 * (its stop pass is fixed at 999), writes nothing while connections stay unrouted, and
 * its batch loop swaps in restored history boards, so the board it saves can be stale.
 * This driver runs the passes itself on one board, counts incomplete connections after
 * each pass and writes the session whenever that count improves. Exits 1 (and prints
 * "failed") when the routing thread throws or no session was written, so route.sh never
 * accepts a partial run.
 *   java -cp freerouting-2.1.0.jar:. Ao3uRoute in.dsn out.ses passes seconds threads [optPasses]
 */
public class Ao3uRoute {
    public static void main(String[] a) throws Exception {
        final int passes = Integer.parseInt(a[2]);
        final long seconds = Long.parseLong(a[3]);
        final int threads = Integer.parseInt(a[4]);
        final int optPasses = a.length > 5 ? Integer.parseInt(a[5]) : 0;
        final String out = a[1];
        RoutingJob job = new RoutingJob();
        final HeadlessBoardManager bm = new HeadlessBoardManager(Locale.US, job);
        try (FileInputStream in = new FileInputStream(a[0])) {
            bm.loadFromSpecctraDsn(in, new BoardObserverAdaptor(), new ItemIdentificationNumberGenerator());
        }
        final RoutingBoard board = bm.get_routing_board();
        RouterSettings rs = new RouterSettings(board);
        rs.maxThreads = threads;
        rs.optimizer.maxThreads = threads;
        rs.optimizer.maxPasses = optPasses;
        rs.set_start_pass_no(1);
        rs.set_stop_pass_no(passes);
        job.board = board;
        job.routerSettings = rs;
        final AtomicReference<Throwable> failure = new AtomicReference<>();
        final int[] result = {Integer.MAX_VALUE};
        StoppableThread t = new StoppableThread() {
            @Override
            protected void thread_action() {
                try {
                    BatchAutorouter ba = new BatchAutorouter(job);
                    Method pass = BatchAutorouter.class.getDeclaredMethod("autoroute_pass", int.class);
                    pass.setAccessible(true);
                    long end = System.currentTimeMillis() + seconds * 1000;
                    int best = Integer.MAX_VALUE;
                    for (int p = 1; p <= passes && System.currentTimeMillis() < end; p++) {
                        boolean more = (Boolean) pass.invoke(ba, p);
                        int inc = new BoardStatistics(board).connections.incompleteCount;
                        System.out.println("pass " + p + " incomplete " + inc);
                        if (inc < best) {
                            best = inc;
                            save(bm, out);
                        }
                        if (!more || inc == 0) {
                            break;
                        }
                    }
                    if (best == 0 && optPasses > 0) {
                        new BatchOptimizer(job).runBatchLoop();
                        if (new BoardStatistics(board).connections.incompleteCount == 0) {
                            save(bm, out);
                        }
                    }
                    result[0] = best;
                } catch (Throwable e) {
                    failure.set(e);
                }
            }
        };
        job.thread = t;
        t.setUncaughtExceptionHandler((th, e) -> failure.compareAndSet(null, e));
        t.start();
        t.join();
        if (failure.get() != null || result[0] == Integer.MAX_VALUE) {
            System.out.println("failed " + (failure.get() == null ? "no pass completed" : failure.get()));
            if (failure.get() != null) {
                failure.get().printStackTrace();
            }
            System.exit(1);
        }
        System.out.println("best incomplete " + result[0]);
        System.exit(0);
    }

    static void save(HeadlessBoardManager bm, String path) {
        try (FileOutputStream o = new FileOutputStream(path)) {
            bm.saveAsSpecctraSessionSes(o, "tzdm-ao-3u");
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }
}
