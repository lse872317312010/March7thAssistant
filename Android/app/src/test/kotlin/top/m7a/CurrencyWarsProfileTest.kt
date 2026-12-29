package top.m7a

import java.nio.charset.CharacterCodingException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import top.m7a.ui.exampleProfile

class CurrencyWarsProfileTest {
    private val catalog = Catalog(emptyMap(), emptyList())
    private val normal = CurrencyWarsType.NORMAL
    private val overclock = CurrencyWarsType.OVERCLOCK

    @Test
    fun allFiveStrategiesRoundTripAndSamplesMatchEffectiveLineups() {
        assertEquals(
            listOf("default", "s2_anaxa_high", "s2_anaxa_a820", "s2_firefly_hanya", "s2_serval_hanya"),
            CurrencyWarsStrategy.entries.map { it.value },
        )
        for (strategy in CurrencyWarsStrategy.entries) {
            val config = TaskConfig(currencyWarsStrategy = strategy)
            assertEquals(strategy.value, decodeTaskConfig(config.encode()).toSettings(catalog)["currencywars_strategy"])
            if (strategy != CurrencyWarsStrategy.DEFAULT) {
                val sample = exampleProfile(strategy)
                assertEquals(strategy, profileBase(sample, normal))
                val custom = config.copy(currencyWarsType = normal, currencyWarsProfile = sample)
                assertEquals(sample, decodeTaskConfig(custom.encode()).toSettings(catalog)["currencywars_profile"])
            }
        }
        val a820 = TaskConfig(currencyWarsStrategy = CurrencyWarsStrategy.S2_ANAXA_A820)
        assertEquals(CurrencyWarsStrategy.S2_ANAXA_HIGH, a820.initialCurrencyWarsStrategy)
        val fallback = exampleProfile(a820.initialCurrencyWarsStrategy)
        assertEquals(fallback, a820.copy(currencyWarsProfile = fallback).activeCurrencyWarsProfile)
        assertEquals("", a820.copy(currencyWarsProfile = exampleProfile(a820.currencyWarsStrategy)).activeCurrencyWarsProfile)
    }

    @Test
    fun touchOverridesAreIsolatedFromWebAndOtherLineups() {
        val strategy = CurrencyWarsStrategy.S2_FIREFLY_HANYA
        val sample = exampleProfile(strategy)
        val touch = TaskConfig(
            currencyWarsStrategy = strategy,
            currencyWarsInmatchGuide = true,
            currencyWarsProfile = sample,
            currencyWarsLossLimit = 1,
            currencyWarsClaimWeekly = false,
        )
        val payload = touch.toSettings(catalog)
        assertEquals(sample, payload["currencywars_profile"])
        assertEquals(1, payload["currencywars_loss_limit"])
        assertEquals(false, payload["currencywars_claim_weekly"])
        assertEquals(false, payload["currencywars_inmatch_guide"])
        val other = touch.copy(currencyWarsStrategy = CurrencyWarsStrategy.S2_SERVAL_HANYA)
        assertEquals("", other.toSettings(catalog)["currencywars_profile"])
        val web = decodeTaskConfig(touch.copy(runMode = RunMode.WEBVIEW_CLOUD).encode())
        val webPayload = web.toSettings(catalog)
        assertEquals("", webPayload["currencywars_profile"])
        assertEquals(3, webPayload["currencywars_loss_limit"])
        assertEquals(true, webPayload["currencywars_claim_weekly"])
        assertEquals(true, webPayload["currencywars_inmatch_guide"])
        assertEquals(touch, web.copy(runMode = RunMode.ADB))
        assertEquals(TaskConfig(), decodeTaskConfig("""{"currencyWarsLossLimit":99,"currencyWarsProfile":false}"""))
    }

    @Test
    fun goldReserveAndEquipmentUseTheSameProfilePayload() {
        for (reserve in listOf(0, 10, 99)) {
            val profile = """{"version":1,"base":"s2_firefly_hanya","reserve_gold":$reserve,"equipment_focus":["流萤","寒鸦"]}"""
            val config = TaskConfig(currencyWarsStrategy = CurrencyWarsStrategy.S2_FIREFLY_HANYA, currencyWarsProfile = profile)
            assertEquals(profile, decodeTaskConfig(config.encode()).toSettings(catalog)["currencywars_profile"])
        }
        val a820 = """{"version":1,"base":"s2_anaxa_a820","reserve_gold":5}"""
        assertEquals(CurrencyWarsStrategy.S2_ANAXA_A820, profileBase(a820, normal))
        assertThrows(ProfileError::class.java) {
            profileBase("""{"version":1,"base":"s2_anaxa_a820","equipment_focus":["那刻夏"]}""", normal)
        }
    }

    @Test
    fun rejectInvalidRulesBeforeSaving() {
        for (rule in listOf(
            """"reserve_gold":-1""",
            """"reserve_gold":100""",
            """"reserve_gold":1.0""",
            """"reserve_gold":true""",
            """"reserve_gold":"10"""",
            """"equipment_focus":null""",
            """"equipment_focus":[]""",
            """"equipment_focus":[" "]""",
            """"equipment_focus":["花火","花火"]""",
            """"equipment_focus":[1]""",
            """"front":[]""",
            """"front":["那刻夏","那刻夏"]""",
            """"back":[null]""",
            """"stars":{"花火":2,"花火":3}""",
            """"stars":{"花火":2.0}""",
            """"stars":{"花火":1}""",
            """"level_from":"3-8"""",
            """"three_star_level":2""",
            """"three_star_level":03""",
            """"level_from":"1-2","extra":true""",
            """"base":"default","front":["花火"]""",
        )) {
            val draft = """{"version":1,"base":"s2_anaxa_high",$rule}"""
            assertThrows(rule, ProfileError::class.java) { profileBase(draft, normal) }
        }
        val standardOnly = """{"version":1,"base":"s2_anaxa_high","level_from":"1-9"}"""
        assertEquals(CurrencyWarsStrategy.S2_ANAXA_HIGH, profileBase(standardOnly, normal))
        assertThrows(ProfileError::class.java) { profileBase(standardOnly, overclock) }
        assertThrows(ProfileError::class.java) { profileBase(exampleProfile(CurrencyWarsStrategy.S2_ANAXA_A820), overclock) }
        assertThrows(ProfileError::class.java) {
            profileBase("""{"version":1,"base":"s2_anaxa_a820","stars":{"那刻夏":2}}""", normal)
        }
        assertThrows(ProfileError::class.java) { profileBase("[".repeat(500) + "]".repeat(500), normal) }
        assertThrows(ProfileError::class.java) { profileBase("字".repeat(3000), normal) }
    }

    @Test
    fun fileInputRejectsInvalidUtf8AndStopsAtSizeLimit() {
        val text = exampleProfile(CurrencyWarsStrategy.S2_ANAXA_HIGH)
        assertEquals(text, readCurrencyWarsProfile(("\uFEFF" + text).byteInputStream()))
        assertThrows(CharacterCodingException::class.java) { readCurrencyWarsProfile(byteArrayOf(-1).inputStream()) }
        val tooLarge = ByteArray(TaskConfig.MAX_PROFILE_BYTES * 3).inputStream()
        assertThrows(ProfileError::class.java) { readCurrencyWarsProfile(tooLarge) }
        assertTrue(tooLarge.available() > TaskConfig.MAX_PROFILE_BYTES)
    }
}
