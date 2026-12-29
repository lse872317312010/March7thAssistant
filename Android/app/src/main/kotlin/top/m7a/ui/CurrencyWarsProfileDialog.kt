package top.m7a.ui

import android.content.ActivityNotFoundException
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import top.m7a.CurrencyWarsStrategy
import top.m7a.ProfileError
import top.m7a.R
import top.m7a.TaskConfig
import top.m7a.activeCurrencyWarsProfile
import top.m7a.initialCurrencyWarsStrategy
import top.m7a.profileBase
import top.m7a.readCurrencyWarsProfile

@Composable
internal fun touchWarsSummary(config: TaskConfig): String {
    val strategy = tr(config.initialCurrencyWarsStrategy.title)
    val displayed = when {
        config.activeCurrencyWarsProfile.isNotEmpty() -> tr(R.string.cw_profile_strategy, strategy)
        else -> strategy
    }
    return tr(R.string.cw_touch_summary, tr(config.currencyWarsType.title), tr(config.currencyWarsDifficulty.title), displayed)
}

internal fun exampleProfile(strategy: CurrencyWarsStrategy): String = when (strategy) {
    CurrencyWarsStrategy.S2_ANAXA_A820 -> """
        {
          "version": 1,
          "base": "s2_anaxa_a820",
          "front": ["那刻夏", "星期日", "花火"],
          "stars": {"花火": 3},
          "reserve_gold": 0
        }
    """
    CurrencyWarsStrategy.S2_FIREFLY_HANYA -> """
        {
          "version": 1,
          "base": "s2_firefly_hanya",
          "front": ["流萤", "花火"],
          "stars": {"寒鸦": 3},
          "reserve_gold": 0,
          "equipment_focus": ["流萤", "寒鸦"],
          "level_from": "1-4"
        }
    """
    CurrencyWarsStrategy.S2_SERVAL_HANYA -> """
        {
          "version": 1,
          "base": "s2_serval_hanya",
          "back": ["寒鸦", "海瑟音"],
          "stars": {"希露瓦": 3},
          "reserve_gold": 0,
          "equipment_focus": ["希露瓦", "寒鸦"],
          "level_from": "1-4"
        }
    """
    else -> """
        {
          "version": 1,
          "base": "s2_anaxa_high",
          "front": ["那刻夏", "星期日", "花火"],
          "back": ["寒鸦"],
          "stars": {"花火": 3},
          "level_from": "1-5",
          "three_star_level": 8,
          "reserve_gold": 0,
          "equipment_focus": ["那刻夏", "昔涟", "刻律德菈"]
        }
    """
}.trimIndent()

/** 导入、示例和清空只改草稿，点保存才替换正在使用的规则。 */
@Composable
internal fun CurrencyWarsProfileRow(context: PageContext) {
    val config = context.config
    var editing by rememberSaveable { mutableStateOf(false) }
    val state = when {
        config.currencyWarsProfile.isEmpty() -> R.string.cw_profile_none
        config.activeCurrencyWarsProfile.isNotEmpty() -> R.string.cw_profile_active
        else -> R.string.cw_profile_paused
    }
    SettingRow(
        tr(R.string.cw_profile), value = tr(state), summary = tr(R.string.cw_profile_summary),
        enabled = context.enabled, onClick = { editing = true },
    )
    if (editing && context.enabled) {
        ProfileEditor(config, onDismiss = { editing = false }) { updated ->
            context.update(updated)
            editing = false
        }
    }
}

@Composable
private fun ProfileEditor(config: TaskConfig, onDismiss: () -> Unit, onSave: (TaskConfig) -> Unit) {
    var draft by rememberSaveable { mutableStateOf(config.currencyWarsProfile) }
    var readError by remember { mutableStateOf<Int?>(null) }
    var reading by remember { mutableStateOf(false) }
    val resolver = LocalContext.current.contentResolver
    val scope = rememberCoroutineScope()
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            reading = true
            scope.launch {
                try {
                    val text = withContext(Dispatchers.IO) {
                        resolver.openInputStream(uri)?.use(::readCurrencyWarsProfile)
                    }
                    if (text.isNullOrBlank()) {
                        readError = R.string.cw_profile_io
                    } else {
                        draft = text
                        readError = null
                    }
                } catch (error: CancellationException) {
                    throw error
                } catch (error: Exception) {
                    readError = (error as? ProfileError)?.reason ?: R.string.cw_profile_io
                } finally {
                    reading = false
                }
            }
        }
    }
    val parsed = remember(draft, config.currencyWarsType) {
        runCatching { if (draft.isBlank()) null else profileBase(draft, config.currencyWarsType) }
    }
    val base = parsed.getOrNull()
    val error = readError ?: (parsed.exceptionOrNull() as? ProfileError)?.reason
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(tr(R.string.cw_profile)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(tr(R.string.cw_profile_help), style = MaterialTheme.typography.bodySmall)
                FlowRow {
                    TextButton(
                        onClick = {
                            try {
                                picker.launch(arrayOf("application/json", "text/plain", "application/octet-stream"))
                            } catch (_: ActivityNotFoundException) {
                                readError = R.string.cw_profile_io
                            } catch (_: SecurityException) {
                                readError = R.string.cw_profile_io
                            }
                        },
                        enabled = !reading,
                    ) { Text(tr(R.string.cw_profile_import)) }
                    TextButton(
                        onClick = { draft = exampleProfile(config.initialCurrencyWarsStrategy); readError = null },
                        enabled = !reading,
                    ) { Text(tr(R.string.cw_profile_example)) }
                    TextButton(
                        onClick = { draft = ""; readError = null }, enabled = !reading,
                    ) { Text(tr(R.string.cw_profile_clear)) }
                }
                OutlinedTextField(
                    value = draft,
                    onValueChange = {
                        if (it.length <= TaskConfig.MAX_PROFILE_BYTES) {
                            draft = it
                            readError = null
                        } else {
                            readError = R.string.cw_profile_size
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                    enabled = !reading, minLines = 5, maxLines = 10,
                    textStyle = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace),
                    isError = error != null, label = { Text(tr(R.string.cw_profile_label)) },
                )
                if (error != null) {
                    Text(tr(error), color = MaterialTheme.colorScheme.error)
                } else if (base != null) {
                    Text(tr(R.string.cw_profile_apply, tr(base.title)))
                } else {
                    Text(tr(R.string.cw_profile_clear_hint))
                }
            }
        },
        confirmButton = {
            TextButton(
                onClick = {
                    onSave(
                        if (base == null) config.copy(currencyWarsProfile = "")
                        else config.copy(currencyWarsProfile = draft, currencyWarsStrategy = base),
                    )
                },
                enabled = !reading && error == null && parsed.isSuccess,
            ) { Text(tr(R.string.cw_profile_save)) }
        },
        dismissButton = { TextButton(onDismiss) { Text(tr(R.string.cancel)) } },
    )
}
