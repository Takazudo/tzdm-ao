// Runs the freerouting 2.1.0 CLI unchanged and keeps the best board it reaches.
// freerouting 2.1.0 ignores -mp and router.job_timeout in CLI mode, its pass loop rips up and re-routes a
// finished board, and the -do file holds whatever the last pass left. So every 3 s this watchdog takes a deep
// copy of the routing board, counts incomplete connections and writes the copy to -Dfr.best whenever the count
// is a new minimum; it asks the router to stop at 0 incomplete or after -Dfr.stop seconds.
import app.freerouting.Freerouting;
import app.freerouting.board.RoutingBoard;
import app.freerouting.core.RoutingJob;
import app.freerouting.core.scoring.BoardStatistics;
import app.freerouting.designforms.specctra.SpecctraSesFileWriter;
import app.freerouting.management.RoutingJobScheduler;
import java.io.FileOutputStream;
import java.io.OutputStream;

public class FrDriver {
    public static void main(String[] args) throws Exception {
        long secs = Long.parseLong(System.getProperty("fr.stop", "600"));
        String best = System.getProperty("fr.best", "best.ses");
        long t0 = System.currentTimeMillis();
        Thread watchdog = new Thread(() -> {
            int min = Integer.MAX_VALUE;
            while (true) {
                try {
                    Thread.sleep(3000L);
                } catch (InterruptedException e) {
                    return;
                }
                boolean late = System.currentTimeMillis() - t0 > secs * 1000L;
                for (RoutingJob job : RoutingJobScheduler.getInstance().listJobs()) {
                    if (job.thread == null || job.board == null) {
                        continue;
                    }
                    try {
                        RoutingBoard copy = job.board.deepCopy();
                        int open = new BoardStatistics(copy).connections.incompleteCount;
                        if (open < min) {
                            try (OutputStream out = new FileOutputStream(best)) {
                                SpecctraSesFileWriter.write(copy, out, "tzdm-ao-1u");
                            }
                            min = open;
                            System.out.println("FrDriver: best " + open + " incomplete at "
                                    + (System.currentTimeMillis() - t0) / 1000 + " s");
                        }
                    } catch (Exception e) {
                        System.out.println("FrDriver: snapshot skipped: " + e);
                    }
                    if (min == 0 || late) {
                        System.out.println("FrDriver: stop requested, best " + min);
                        job.thread.request_stop_auto_router();
                        return;
                    }
                }
            }
        });
        watchdog.setDaemon(true);
        watchdog.start();
        Freerouting.main(args);
    }
}
