package org.march7th.deviceservice.core;

import org.json.JSONException;
import org.json.JSONObject;
import org.march7th.deviceservice.protocol.Protocol;

import java.util.function.BooleanSupplier;

/** 退出弹窗的取消操作：同一轮至多三次，同一次取消请求不能重放。 */
final class SdkExitRecovery {
    interface Host {
        long now();
        String problem() throws Exception;
        /** 在输入锁内、真正发送 DOWN 前调用 allowed。未尝试时返回 null。 */
        TouchReceipt tap(BooleanSupplier allowed) throws Exception;
    }

    private String episode;
    private long deadline;
    private long lastAttempt = -1;
    private long lastSent = -2000;
    private int attempts;
    private boolean releaseUncertain;

    synchronized JSONObject cancel(String key, long attempt, long requestedDeadline, Host host) throws JSONException {
        if (!key.equals(episode)) {
            episode = key;
            deadline = Math.min(requestedDeadline, host.now() + 15000);
            attempts = 0;
            releaseUncertain = false;
            lastAttempt = -1;
            lastSent = -2000;
        }
        deadline = Math.min(deadline, requestedDeadline);
        JSONObject out = new JSONObject().put("attempted", false).put("delivered", false);
        if (releaseUncertain) return out.put("status", "release_uncertain");
        if (attempts >= 3) return out.put("status", "exhausted");
        if (attempt <= lastAttempt) return out.put("status", "attempt_already_used");
        if (host.now() - lastSent < 1000) return out.put("status", "waiting");
        String[] blocked = {null};
        BooleanSupplier allowed = () -> {
            try {
                if (Thread.currentThread().isInterrupted()) blocked[0] = "stopped";
                else if (host.now() >= deadline) blocked[0] = "deadline";
                else blocked[0] = host.problem();
                if (blocked[0] == null && host.now() >= deadline) blocked[0] = "deadline";
                if (blocked[0] != null) return false;
                attempts++;
                lastAttempt = attempt;
                lastSent = host.now();
                out.put("attempted", true);
                return true;
            } catch (Exception error) {
                if (error instanceof InterruptedException) Thread.currentThread().interrupt();
                blocked[0] = "unavailable";
                return false;
            }
        };
        String release = "uncertain";
        try {
            TouchReceipt receipt = host.tap(allowed);
            if (!out.optBoolean("attempted")) {
                return out.put("status", blocked[0] == null ? "active_gesture" : blocked[0]);
            }
            if (receipt == TouchReceipt.UP || receipt == TouchReceipt.CANCELLED) release = receipt.release;
            out.put("delivered", receipt == TouchReceipt.UP);
        } catch (Exception error) {
            if (error instanceof InterruptedException) Thread.currentThread().interrupt();
            out.put("error", Logger.describe(error));
            if (!out.optBoolean("attempted")) return out.put("status", "unavailable");
            if (error instanceof CommandException) {
                CommandException failure = (CommandException) error;
                out.put("error_code", failure.code);
                if (failure.details != null && failure.details.has("release")) {
                    // 抬起时被拒绝也可能已执行清理，必须优先读取取消回执。
                    if ("cancel".equals(failure.details.optString("release"))) release = "cancel";
                } else if (Protocol.E_INJECT_DENIED.equals(failure.code)) {
                    release = "none"; // DOWN 明确未派发。
                }
            }
        }
        // 即使旧客户端忽略新字段，同一弹窗也不能在释放存疑时再补点。
        releaseUncertain = "uncertain".equals(release);
        return out.put("status", "requested").put("release", release);
    }
}
