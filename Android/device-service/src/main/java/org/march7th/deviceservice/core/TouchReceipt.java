package org.march7th.deviceservice.core;

import org.json.JSONException;
import org.json.JSONObject;
import org.march7th.deviceservice.protocol.Protocol;

/** 单次注入的派发结果与触点清理结果。CANCEL 只能确认清理，不能证明点击生效。 */
enum TouchReceipt {
    ACTIVE(true, null),
    UP(true, "up"),
    CANCELLED(false, "cancel"),
    UNCERTAIN(false, "uncertain");

    interface Event {
        boolean send() throws CommandException;
    }

    final boolean delivered;
    final String release;

    TouchReceipt(boolean delivered, String release) {
        this.delivered = delivered;
        this.release = release;
    }

    static TouchReceipt send(boolean down, boolean up, int displayId, Event event, Event cleanup)
            throws CommandException {
        try {
            if (event.send()) return up ? UP : ACTIVE;
        } catch (CommandException | RuntimeException error) {
            // 明确拒绝 DOWN 时没有新增触点，不能取消该屏已有的其它手势。
            if (down && error instanceof CommandException
                    && Protocol.E_INJECT_DENIED.equals(((CommandException) error).code)) {
                throw error;
            }
            throw cancel(cleanup).failure(error, displayId);
        }
        // WAIT_FOR_RESULT 返回 false 也可能是等待超时。只尝试一次 CANCEL，绝不重放原动作。
        TouchReceipt receipt = cancel(cleanup);
        if (down) {
            throw receipt.failure(new CommandException(Protocol.E_INJECT_FAILED,
                    "touch down was not confirmed on display " + displayId), displayId);
        }
        return receipt;
    }

    static TouchReceipt cancel(Event event) {
        try {
            return event.send() ? CANCELLED : UNCERTAIN;
        } catch (CommandException | RuntimeException e) {
            Logger.w("cannot confirm touch cancellation", e);
            return UNCERTAIN;
        }
    }

    CommandException failure(Exception error, int displayId) {
        CommandException original = error instanceof CommandException ? (CommandException) error
                : new CommandException(Protocol.E_INTERNAL, Logger.describe(error));
        JSONObject details = original.details == null ? new JSONObject() : original.details;
        try {
            // 与正常回执相同，下一次认图必须来自取消操作之后。
            details.put("input_ns", System.nanoTime());
            details.put("display_id", displayId);
            details.put("release", release);
        } catch (JSONException ignored) {
            return original;
        }
        return new CommandException(original.code, original.getMessage(), details);
    }
}
