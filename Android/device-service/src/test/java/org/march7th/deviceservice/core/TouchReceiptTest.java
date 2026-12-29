package org.march7th.deviceservice.core;

import org.json.JSONObject;
import org.junit.Test;
import org.march7th.deviceservice.protocol.Protocol;

import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.*;

public class TouchReceiptTest {
    @Test
    public void onlyAnAcceptedUpCompletesTheRequestedGesture() throws Exception {
        List<String> actions = new ArrayList<>();
        for (String action : List.of("DOWN", "MOVE", "UP")) {
            TouchReceipt receipt = TouchReceipt.send(action.equals("DOWN"), action.equals("UP"), 2,
                    () -> actions.add(action), () -> actions.add("CANCEL"));
            assertTrue(receipt.delivered);
            assertEquals(action.equals("UP") ? "up" : null, receipt.release);
        }
        assertEquals(List.of("DOWN", "MOVE", "UP"), actions);
    }

    @Test
    public void rejectedMoveOrUpIsNeverRetriedEvenWhenCancelFails() throws Exception {
        for (String action : List.of("MOVE", "UP")) {
            for (boolean cancelled : new boolean[]{true, false}) {
                List<String> actions = new ArrayList<>();
                TouchReceipt receipt = TouchReceipt.send(false, action.equals("UP"), 87,
                        () -> { actions.add(action); return false; },
                        () -> { actions.add("CANCEL"); return cancelled; });
                assertEquals(List.of(action, "CANCEL"), actions);
                assertFalse(receipt.delivered);
                assertEquals(cancelled ? "cancel" : "uncertain", receipt.release);
            }
        }
    }

    @Test
    public void failedDownPreservesInjectionErrorAndIncludesCancelTime() {
        long[] cancelled = {0};
        CommandException failed = assertThrows(CommandException.class, () ->
                TouchReceipt.send(true, false, 87, () -> false, () -> {
                    cancelled[0] = System.nanoTime();
                    return true;
                }));
        assertEquals(Protocol.E_INJECT_FAILED, failed.code);
        assertEquals("cancel", failed.details.getString("release"));
        assertEquals(87, failed.details.getInt("display_id"));
        assertNotEquals(0, cancelled[0]);
        assertTrue(failed.details.getLong("input_ns") >= cancelled[0]);
    }

    @Test
    public void aDispatchExceptionDoesNotHideTheCleanupOutcome() {
        for (String action : List.of("DOWN", "MOVE", "UP")) {
            List<String> actions = new ArrayList<>();
            CommandException failed = assertThrows(CommandException.class, () ->
                    TouchReceipt.send(action.equals("DOWN"), action.equals("UP"), 2,
                            () -> {
                                actions.add(action);
                                throw new CommandException(Protocol.E_INJECT_FAILED, "timeout",
                                        new JSONObject().put("cause", "binder"));
                            },
                            () -> {
                                actions.add("CANCEL");
                                throw new IllegalStateException("cancel timed out");
                            }));
            assertEquals(List.of(action, "CANCEL"), actions);
            assertEquals(Protocol.E_INJECT_FAILED, failed.code);
            assertEquals("timeout", failed.getMessage());
            assertEquals("binder", failed.details.getString("cause"));
            assertEquals("uncertain", failed.details.getString("release"));
            assertEquals(2, failed.details.getInt("display_id"));
            assertTrue(failed.details.has("input_ns"));
        }
    }

    @Test
    public void deniedDownDoesNotCancelExistingTouches() {
        CommandException denied = new CommandException(Protocol.E_INJECT_DENIED, "denied");
        assertSame(denied, assertThrows(CommandException.class, () -> TouchReceipt.send(true, false, 2,
                () -> { throw denied; }, () -> { throw new AssertionError("unexpected CANCEL"); })));
        assertNull(denied.details);
    }
}
