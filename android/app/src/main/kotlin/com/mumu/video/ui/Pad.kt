package com.mumu.video.ui

import android.view.InputDevice
import android.view.KeyEvent
import com.mumu.video.core.Log

/**
 * 手柄按键归一化。
 *
 * 母体直接读 /dev/input 的 ANBERNIC-keys 节点;安卓上系统已经把游戏手柄
 * 抽象成 KeyEvent(BUTTON_A / DPAD_* / BUTTON_L1…),所以这里只做一张映射表。
 * 掌机固件的坑在于同一颗键在不同盒子上报的 keyCode 不一样(有的把 A 键报成
 * DPAD_CENTER,把 L3 报成 THUMBLINK),所以一颗逻辑键允许挂多个来源码。
 */
object Pad {
    private val MAP = HashMap<Int, String>()

    init {
        fun put(code: Int, name: String) { MAP[code] = name }
        put(KeyEvent.KEYCODE_DPAD_UP, "UP")
        put(KeyEvent.KEYCODE_DPAD_DOWN, "DOWN")
        put(KeyEvent.KEYCODE_DPAD_LEFT, "LEFT")
        put(KeyEvent.KEYCODE_DPAD_RIGHT, "RIGHT")
        put(KeyEvent.KEYCODE_DPAD_CENTER, "A")
        put(KeyEvent.KEYCODE_BUTTON_A, "A")
        put(KeyEvent.KEYCODE_ENTER, "A")
        put(KeyEvent.KEYCODE_BUTTON_B, "B")
        put(KeyEvent.KEYCODE_ESCAPE, "B")
        put(KeyEvent.KEYCODE_BUTTON_X, "X")
        put(KeyEvent.KEYCODE_BUTTON_Y, "Y")
        put(KeyEvent.KEYCODE_BUTTON_L1, "L1")
        put(KeyEvent.KEYCODE_BUTTON_R1, "R1")
        put(KeyEvent.KEYCODE_BUTTON_L2, "L2")
        put(KeyEvent.KEYCODE_BUTTON_R2, "R2")
        put(KeyEvent.KEYCODE_BUTTON_SELECT, "SELECT")
        put(KeyEvent.KEYCODE_BUTTON_START, "START")   // 母体:START = 小窗↔全屏切换
        put(KeyEvent.KEYCODE_BUTTON_MODE, "MENU")
        put(KeyEvent.KEYCODE_MENU, "MENU")
        put(KeyEvent.KEYCODE_BUTTON_THUMBL, "MENU")
        put(KeyEvent.KEYCODE_BUTTON_THUMBR, "MENU")
        // 硬件音量键不拦:安卓上它应该控系统媒体音量。母体当年把音量键映射成
        // App 内音量,是因为那台 Linux 掌机没有系统音量条。
    }

    const val HOLD_MS = 900L

    private val downAt = HashMap<String, Long>()
    private val held = HashSet<String>()

    /** 方向键当前是否还按着(长按连续快进要用)。 */
    fun heldDir(): String? {
        for (d in arrayOf("LEFT", "RIGHT", "UP", "DOWN")) if (held.contains(d)) return d
        return null
    }

    fun isGamepadKey(ev: KeyEvent): Boolean = MAP.containsKey(ev.keyCode) ||
        ev.source and InputDevice.SOURCE_GAMEPAD == InputDevice.SOURCE_GAMEPAD ||
        ev.source and InputDevice.SOURCE_JOYSTICK == InputDevice.SOURCE_JOYSTICK

    /** 一次按键的阶段:down / repeat / up / hold。 */
    class KeyEv(val name: String, val phase: String)

    val DIRS = setOf("UP", "DOWN", "LEFT", "RIGHT")

    /**
     * 把 KeyEvent 变成逻辑事件;返回 null 表示不关心。
     * 抬起时如果按够久补一个 hold(母体同规则)。
     */
    fun onKey(ev: KeyEvent): KeyEv? {
        val name = MAP[ev.keyCode] ?: return null
        when (ev.action) {
            KeyEvent.ACTION_DOWN -> {
                if (ev.repeatCount == 0) {
                    // 已在按住集合里又收到 repeatCount==0 的 DOWN:有些手柄/驱动会把一次
                    // 按压拆成多个 DOWN。当重复处理,否则一次 L2 单击会被算成两次按下。
                    if (name in held) return KeyEv(name, "repeat")
                    downAt[name] = System.currentTimeMillis()
                    held.add(name)
                    return KeyEv(name, "down")
                }
                return KeyEv(name, "repeat")
            }
            KeyEvent.ACTION_UP -> {
                held.remove(name)
                val t0 = downAt.remove(name) ?: return null
                return KeyEv(name,
                             if (System.currentTimeMillis() - t0 >= HOLD_MS) "hold" else "up")
            }
        }
        return null
    }

    /** 清掉按住状态(切后台时 ACTION_UP 可能收不到,不清会一直占着)。 */
    fun reset() {
        downAt.clear()
        held.clear()
        stickDir = null
    }

    /** 摇杆 → 方向:安卓的摇杆只有 MotionEvent,得自己造重复。 */
    private var stickLast = 0L
    private var stickDir: String? = null

    fun onStick(ev: android.view.MotionEvent): String? {
        if (ev.source and (InputDevice.SOURCE_JOYSTICK or InputDevice.SOURCE_GAMEPAD) == 0) {
            return null
        }
        val x = ev.getAxisValue(MotionEventAxisX)
        val y = ev.getAxisValue(MotionEventAxisY)
        val dead = 0.55f
        val dir = when {
            x > dead -> "RIGHT"
            x < -dead -> "LEFT"
            y > dead -> "DOWN"
            y < -dead -> "UP"
            else -> null
        }
        if (dir == null) {
            stickDir = null
            return null
        }
        val t = System.currentTimeMillis()
        if (dir != stickDir) {
            stickDir = dir
            stickLast = t
            return dir
        }
        if (t - stickLast > 260) {
            stickLast = t
            return dir
        }
        return null
    }

    /**
     * 固件内置手柄(singleadc-joypad):它的上报键码会被系统「XBOX/NS 风格手柄」开关
     * (Settings.System.joystick_mode → 内核 remapkey_xbox_switch)换过一次,
     * 软件层做 A/B 交换时必须把它算进去。外接蓝牙/USB 手柄不此列。
     */
    fun isBuiltinPad(dev: InputDevice?): Boolean {
        dev ?: return false
        return try {
            if (dev.vendorId == 0x484B) return true
            val n = (dev.name ?: "").lowercase()
            "retrogame_joypad" in n || "singleadc" in n
        } catch (e: Exception) {
            false
        }
    }
    
    /** 有没有接手柄(用来决定顶部提示显示按键还是手势)。 */
    fun hasGamepad(): Boolean = try {
        InputDevice.getDeviceIds().any { id ->
            val d = InputDevice.getDevice(id) ?: return@any false
            if (id == android.view.KeyCharacterMap.VIRTUAL_KEYBOARD) return@any false
            d.sources and InputDevice.SOURCE_GAMEPAD == InputDevice.SOURCE_GAMEPAD
        }
    } catch (e: Exception) {
        Log.error("枚举输入设备失败", e)
        false
    }

    /**
     * Nintendo Switch(NS) 布局手柄: 系统按【物理位置】上报,
     * 脸键的 A/B、X/Y 与手柄上的字母相反(NS 的 A 在右、B 在下)。
     * vendor 0x057e = Nintendo; 部分第三方 NS 布局手柄靠名字认。
     */
    fun isNintendoDevice(dev: InputDevice?): Boolean {
        dev ?: return false
        return try {
            if (dev.vendorId == 0x057E) return true
            val n = (dev.name ?: "").lowercase()
            "nintendo" in n || "joy-con" in n || "joycon" in n || "switch pro" in n
        } catch (e: Exception) {
            false
        }
    }

    /** NS 布局: 交换脸键, 让“A=确认(手柄上的 A 键)、B=返回(手柄上的 B 键)”。 */
    fun swapFace(name: String): String = when (name) {
        "A" -> "B"
        "B" -> "A"
        "X" -> "Y"
        "Y" -> "X"
        else -> name
    }

    private const val MotionEventAxisX = 0
    private const val MotionEventAxisY = 1
}
