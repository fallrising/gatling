import java.util.Arrays;

/** Test entry point: stop only at the checkpoint chosen by the parent process. */
public class FaultLab {
    public static void main(String[] args) throws Exception {
        Lab.checkpoint = point -> {
            if (!point.equals(args[2])) return;
            System.out.println(point);
            System.out.flush();
            try {
                if (System.in.read() != 'G') throw new IllegalStateException("missing resume signal");
            } catch (java.io.IOException e) { throw new java.io.UncheckedIOException(e); }
        };
        Lab.main(Arrays.copyOf(args, 2));
    }
}
