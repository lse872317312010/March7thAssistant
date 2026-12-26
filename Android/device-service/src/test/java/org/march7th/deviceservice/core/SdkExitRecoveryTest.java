package org.march7th.deviceservice.core;

import org.json.JSONObject;
import org.junit.Test;
import org.march7th.deviceservice.protocol.Protocol;
import java.util.function.BooleanSupplier;
import static org.junit.Assert.*;

public class SdkExitRecoveryTest {
    private static class Host implements SdkExitRecovery.Host {
        long now = 2000;
        int inputs;
        String problem;
        Runnable beforeInput = () -> {};
        TouchReceipt receipt = TouchReceipt.UP;
        Exception error;
        public long now() { return now; }
        public String problem() { return problem; }
        public TouchReceipt tap(BooleanSupplier allowed) throws Exception {
            beforeInput.run();
            if (!allowed.getAsBoolean()) return null;
            inputs++;
            if (error != null) throw error;
            return receipt;
        }
    }

    @Test
    public void limitsOneEpisodeAndDoesNotReplayACancelAttempt() throws Exception {
        SdkExitRecovery recovery = new SdkExitRecovery();
        Host host = new Host();
        assertTrue(recovery.cancel("sdk-1", 10, 15000, host).getBoolean("attempted"));
        host.now += 1500;
        assertFalse(recovery.cancel("sdk-1", 10, 15000, host).getBoolean("attempted"));
        assertTrue(recovery.cancel("sdk-1", 11, 15000, host).getBoolean("attempted"));
        host.now += 1500;
        assertTrue(recovery.cancel("sdk-1", 12, 15000, host).getBoolean("attempted"));
        host.now += 1500;
        assertEquals("exhausted", recovery.cancel("sdk-1", 13, 15000, host).getString("status"));
        assertEquals(3, host.inputs);
        assertTrue(recovery.cancel("sdk-2", 14, 15000, host).getBoolean("attempted"));
    }

    @Test
    public void rechecksContextDeadlineAndStopAfterWaitingForTheInputLock() throws Exception {
        for (String block : new String[]{"sdk_changed", "task_changed", "display_changed", "stopped", "deadline"}) {
            SdkExitRecovery recovery = new SdkExitRecovery();
            Host host = new Host();
            host.beforeInput = () -> {
                if (block.equals("deadline")) host.now = 15000;
                else host.problem = block;
            };
            JSONObject result = recovery.cancel("sdk-1", 10, 15000, host);
            assertFalse(result.toString(), result.getBoolean("attempted"));
            assertEquals(block, result.getString("status"));
            assertFalse(result.has("release"));
            assertEquals(0, host.inputs);
        }
    }

    @Test
    public void aSlowContextQueryCannotExtendTheDeadline() throws Exception {
        Host host = new Host() {
            public String problem() { now = 16000; return null; }
        };
        JSONObject result = new SdkExitRecovery().cancel("sdk-1", 10, 15000, host);
        assertFalse(result.getBoolean("attempted"));
        assertEquals("deadline", result.getString("status"));
        assertEquals(0, host.inputs);
    }

    @Test
    public void onlyUpDeliversTheSdkTapAndUncertainReleasePreventsRetries() throws Exception {
        for (TouchReceipt receipt : new TouchReceipt[]{TouchReceipt.UP, TouchReceipt.CANCELLED,
                TouchReceipt.UNCERTAIN, TouchReceipt.ACTIVE, null}) {
            Host host = new Host();
            host.receipt = receipt;
            SdkExitRecovery recovery = new SdkExitRecovery();
            JSONObject result = recovery.cancel("sdk-1", 1, 15000, host);
            assertTrue(result.getBoolean("attempted"));
            assertEquals(receipt == TouchReceipt.UP, result.getBoolean("delivered"));
            String expected = receipt == TouchReceipt.UP ? "up" : receipt == TouchReceipt.CANCELLED ? "cancel" : "uncertain";
            assertEquals(expected, result.getString("release"));
            if ("uncertain".equals(expected)) {
                host.now += 1500;
                assertEquals("release_uncertain", recovery.cancel("sdk-1", 2, 15000, host).getString("status"));
                assertEquals(1, host.inputs);
            }
        }
    }

    @Test
    public void distinguishesDeniedDownFromDeniedUpAndInterruptedTap() throws Exception {
        CommandException denied = new CommandException(Protocol.E_INJECT_DENIED, "denied");
        for (String release : new String[]{"none", "cancel", "uncertain"}) {
            Host host = new Host();
            if ("none".equals(release)) host.error = denied;
            else host.error = new CommandException(denied.code, denied.getMessage(),
                    new JSONObject().put("release", release));
            JSONObject result = new SdkExitRecovery().cancel("sdk-1", 1, 15000, host);
            assertTrue(result.getBoolean("attempted"));
            assertFalse(result.getBoolean("delivered"));
            assertEquals(release, result.getString("release"));
            assertEquals(denied.code, result.getString("error_code"));
        }
        Host host = new Host();
        host.error = new IllegalStateException("tap aborted");
        JSONObject result = new SdkExitRecovery().cancel("sdk-1", 1, 15000, host);
        assertFalse(result.getBoolean("delivered"));
        assertEquals("uncertain", result.getString("release"));
    }
}
