package top.m7a

import java.io.InputStream

/** 对应引擎开局时的策略选择。续局按存档的实际模式再次确认。 */
internal val TaskConfig.initialCurrencyWarsStrategy: CurrencyWarsStrategy
    get() = if (currencyWarsType == CurrencyWarsType.OVERCLOCK && currencyWarsStrategy == CurrencyWarsStrategy.S2_ANAXA_A820) {
        CurrencyWarsStrategy.S2_ANAXA_HIGH
    } else {
        currencyWarsStrategy
    }

/** 切到网页版或另一套阵容时暂存自定义规则，不能把它们应用到不匹配的阵容。 */
internal val TaskConfig.activeCurrencyWarsProfile: String
    get() {
        if (runMode != RunMode.ADB || currencyWarsProfile.isEmpty()) return ""
        val base = runCatching { profileBase(currencyWarsProfile, currencyWarsType) }.getOrNull()
        return if (base == initialCurrencyWarsStrategy) currencyWarsProfile else ""
    }

internal class ProfileError(val reason: Int) : IllegalArgumentException()

/** 不相信文件选择器提供的大小，最多读取上限加一个字节。 */
internal fun readCurrencyWarsProfile(input: InputStream): String {
    val bytes = ByteArray(TaskConfig.MAX_PROFILE_BYTES + 1)
    var length = 0
    while (length < bytes.size) {
        val count = input.read(bytes, length, bytes.size - length)
        if (count < 0) break
        if (count == 0) throw ProfileError(R.string.cw_profile_io)
        length += count
    }
    if (length == bytes.size) throw ProfileError(R.string.cw_profile_size)
    return bytes.decodeToString(endIndex = length, throwOnInvalidSequence = true).removePrefix("\uFEFF")
}

private val fields = setOf(
    "version", "base", "front", "back", "stars", "level_from", "three_star_level", "reserve_gold", "equipment_focus",
)

/** 先校验文件格式和模式。角色归属随上游阵容表变化，启动前由 Python 用同一份名单核对。 */
internal fun profileBase(text: String, type: CurrencyWarsType): CurrencyWarsStrategy {
    if (text.toByteArray().size > TaskConfig.MAX_PROFILE_BYTES) throw ProfileError(R.string.cw_profile_size)
    val root = try {
        Json.decode(text, strict = true) as? Map<*, *>
    } catch (_: IllegalArgumentException) {
        null
    } ?: throw ProfileError(R.string.cw_profile_json)
    if (root["version"] != 1L || root.keys.any { it !is String || it !in fields } || root.size < 3) {
        throw ProfileError(R.string.cw_profile_schema)
    }
    val base = CurrencyWarsStrategy.entries.firstOrNull { it.value == root["base"] && it != CurrencyWarsStrategy.DEFAULT }
        ?: throw ProfileError(R.string.cw_profile_base)
    val a820 = base == CurrencyWarsStrategy.S2_ANAXA_A820
    if (a820 && (type != CurrencyWarsType.NORMAL || "level_from" in root || "three_star_level" in root || "equipment_focus" in root)) {
        throw ProfileError(R.string.cw_profile_a820)
    }
    if ("reserve_gold" in root) {
        val reserve = root["reserve_gold"] as? Long
        if (reserve == null || reserve !in 0L..99L) throw ProfileError(R.string.cw_profile_reserve)
    }
    for (field in listOf("front", "back", "equipment_focus")) {
        if (field !in root) continue
        val row = root[field] as? List<*>
        if (row.isNullOrEmpty() || row.any { it !is String || it.isBlank() } || row.distinct().size != row.size) {
            throw ProfileError(R.string.cw_profile_order)
        }
    }
    if ("stars" in root) {
        val stars = root["stars"] as? Map<*, *>
        if (stars.isNullOrEmpty() || stars.any { (key, value) ->
                key !is String || key.isBlank() || value !is Long || value !in 2L..3L
            } || (a820 && "那刻夏" in stars && stars["那刻夏"] != 3L)
        ) throw ProfileError(R.string.cw_profile_stars)
    }
    if ("level_from" in root) {
        val stage = root["level_from"] as? String
        val valid = if (type == CurrencyWarsType.NORMAL) Regex("1-[1-9]|[23]-[1-7]") else Regex("1-[1-6]|[23]-[1-5]")
        if (stage == null || !stage.matches(valid)) throw ProfileError(R.string.cw_profile_stage)
    }
    if ("three_star_level" in root) {
        val level = root["three_star_level"] as? Long
        if (level == null || level !in 3L..10L) throw ProfileError(R.string.cw_profile_level)
    }
    return base
}
