local mod = { manages_status = true }
local bridge = require('bridge')
local hotkey = require('hotkey')

local environment, probeElapsed, tickElapsed, syncElapsed, lastSig, lastStatus, lastSyncPayload
local telemElapsed, telemLoaded, telemFile, telemActiveFlag = 0, false, nil, nil
local visibleOverride = nil
local cachedFocused = true
local checkToggleKey = hotkey.new()

local function execute(ctx, source)
  return bridge.execute(ctx.game, environment, source, '@AzurLua/world.radar.beta')
end

local function isTyping(ctx)
  if not environment then return false end
  local ok, rows = pcall(execute, ctx, [[
    local es = CS.UnityEngine.EventSystems.EventSystem.current
    if not es or not es.currentSelectedGameObject then return false end
    local go = es.currentSelectedGameObject
    return go:GetComponent(typeof(CS.UnityEngine.UI.InputField)) ~= nil or go:GetComponent(typeof(CS.TMPro.TMP_InputField)) ~= nil
  ]])
  return ok and rows and rows[1] == true
end

local function isFocused(ctx)
  if not environment then return true end
  local ok, rows = pcall(execute, ctx, 'return CS.UnityEngine.Application.isFocused')
  return not ok or (rows and rows[1] ~= false)
end


function mod.on_start(ctx)
  environment = nil
  probeElapsed = 0
  tickElapsed = 0
  syncElapsed = 0
  lastSig = nil
  lastSyncPayload = nil
  lastStatus = nil
  visibleOverride = nil
  telemElapsed = 0
  telemLoaded = false
  telemFile = nil
  telemActiveFlag = nil
  ctx.report('ready', '等待游戏世界就绪')
end

function mod.on_tick(ctx, dt)
  local step = math.min(dt, 1)
  if not environment then
    probeElapsed = probeElapsed + step
    if probeElapsed < 0.5 then return end
    probeElapsed = 0
    if ctx.world_ready and not ctx.world_ready() then return end
    local ok, env = pcall(bridge.environment, ctx.game)
    if not ok or not env then return end
    environment = env
    execute(ctx, require('render'))
    return
  end

  local focused = cachedFocused
  local typing = function() return isTyping(ctx) end
  local togglePressed, toggleLabel = checkToggleKey(function(k, d)
    if k == 'hotkey_vk' then return ctx.setting('hotkey_vk', 117) end
    return ctx.setting(k, d)
  end, ctx.key_down, focused, typing)

  if togglePressed then
    local cur = visibleOverride
    if cur == nil then cur = ctx.setting('enabled_on_start', true) end
    visibleOverride = not cur
    lastSig = nil
  end


  -- [v1.1.0] Built-in read-only telemetry bridge for ChestRunner (0 cost when active.flag absent)
  telemElapsed = telemElapsed + step
  if telemElapsed >= 0.10 then
    telemElapsed = 0
    local g = ctx.game
    if not telemFile then
      telemFile = g.find('System.IO', 'File')
    end
    if not telemActiveFlag then
      local lad = (os and os.getenv) and os.getenv('LOCALAPPDATA') or nil
      if not lad or lad == '' then
        local okEnv, rowsEnv = pcall(execute, ctx, 'return CS.System.Environment.GetFolderPath(CS.System.Environment.SpecialFolder.LocalApplicationData)')
        if okEnv and rowsEnv and type(rowsEnv[1]) == 'string' and rowsEnv[1] ~= '' then
          lad = rowsEnv[1]
        end
      end
      if lad and lad ~= '' then
        telemActiveFlag = lad .. '\\AzurChestRunner\\state\\active.flag'
      end
    end
    if telemFile and telemActiveFlag then
      local isActive = g.invoke(telemFile, 'Exists', {'System.String'}, telemActiveFlag)
      if isActive then
        if not telemLoaded then
          local okL = pcall(execute, ctx, require('telemetry'))
          if okL then telemLoaded = true end
          return
        end
        if telemLoaded then
          pcall(execute, ctx, 'local r=__NAV_TELEM_STEP(); if r then CS.System.IO.File.WriteAllText(__NAV_TELEM_OUT, r) end')
          if lastSig then return end
        end
      end
    end
  end

  tickElapsed = tickElapsed + step
  syncElapsed = syncElapsed + step
  if lastSig and tickElapsed < 0.60 then return end
  tickElapsed = 0

  local vis = visibleOverride
  if vis == nil then vis = ctx.setting('enabled_on_start', true) end

  local routeTarget = tostring(ctx.setting('route_target', 'daily_and_eggs') or 'daily_and_eggs')
  local rDaily = (routeTarget == 'daily_and_eggs' or routeTarget == 'daily_only' or routeTarget == 'all')
  local rEggs  = (routeTarget == 'daily_and_eggs' or routeTarget == 'eggs_only' or routeTarget == 'all')
  local rPerm  = (routeTarget == 'all')
  local uiAlpha = tonumber(ctx.setting('ui_opacity', 0.92)) or 0.92

  local cfg = {
    visible            = vis == true,
    alwaysShowPriority = true,
    showChestDaily     = ctx.setting('show_chest_daily', true) ~= false,
    showChestMimic     = ctx.setting('show_chest_mimic', true) ~= false,
    showChestHoly      = ctx.setting('show_chest_holy', true) ~= false,
    showChestGold      = ctx.setting('show_chest_gold', true) ~= false,
    showChestIron      = ctx.setting('show_chest_iron', true) ~= false,
    showChestWood      = ctx.setting('show_chest_wood', true) ~= false,
    showDynEggR4       = ctx.setting('show_dyn_egg_r4', true) ~= false,
    showDynEggRare     = ctx.setting('show_dyn_egg_rare', true) ~= false,
    showDynEggElem     = ctx.setting('show_dyn_egg_elem', true) ~= false,
    showElemHuo        = ctx.setting('show_elem_huo', true) ~= false,
    showElemShui       = ctx.setting('show_elem_shui', true) ~= false,
    showElemBing       = ctx.setting('show_elem_bing', true) ~= false,
    showElemFeng       = ctx.setting('show_elem_feng', true) ~= false,
    showElemMu         = ctx.setting('show_elem_mu', true) ~= false,
    showElemDi         = ctx.setting('show_elem_di', true) ~= false,
    showElemLei        = ctx.setting('show_elem_lei', true) ~= false,
    showElemGuang      = ctx.setting('show_elem_guang', true) ~= false,
    showElemAn         = ctx.setting('show_elem_an', true) ~= false,
    showDynEggNormal   = ctx.setting('show_dyn_egg_normal', false) == true,
    showFixedEggRare   = ctx.setting('show_fixed_egg_rare', true) ~= false,
    showFixedEggNormal = ctx.setting('show_fixed_egg_normal', false) == true,
    routeEnabled       = ctx.setting('route_enabled', true) ~= false,
    routeIncludeDaily  = rDaily,
    routeIncludeEggs   = rEggs,
    routeIncludePerm   = rPerm,
    routeMaxJump       = math.floor(tonumber(ctx.setting('route_max_jump', 450)) or 450),
    showBigMap         = ctx.setting('show_bigmap', true) ~= false,
    bigMapScalePct     = math.floor(tonumber(ctx.setting('bigmap_scale_pct', 100)) or 100),
    bigMapOpacity      = uiAlpha,
    bigMapLabels       = true,
    showMiniMap        = ctx.setting('show_minimap', true) ~= false,
    showMiniMapRoute   = ctx.setting('show_minimap_route', true) ~= false,
    miniMapScalePct    = math.floor(tonumber(ctx.setting('minimap_scale_pct', 100)) or 100),
    miniMapOpacity     = uiAlpha,
    showHud            = ctx.setting('show_hud', true) ~= false,
    hudScalePct        = math.floor(tonumber(ctx.setting('hud_scale_pct', 100)) or 100),
    hudOpacity         = uiAlpha,
    hudNearest         = math.floor(tonumber(ctx.setting('hud_nearest_count', 8)) or 8),
    hudMaxRange        = 2000,
    hudChestCompact    = ctx.setting('hud_chest_compact', false) == true,
  }

  local parts = {}
  for _, k in ipairs({
    'visible', 'alwaysShowPriority',
    'showChestDaily', 'showChestMimic', 'showChestHoly', 'showChestGold', 'showChestIron', 'showChestWood',
    'showDynEggR4', 'showDynEggRare', 'showDynEggElem',
    'showElemHuo', 'showElemShui', 'showElemBing', 'showElemFeng', 'showElemMu', 'showElemDi', 'showElemLei', 'showElemGuang', 'showElemAn',
    'showDynEggNormal',
    'showFixedEggRare', 'showFixedEggNormal',
    'routeEnabled', 'routeIncludeDaily', 'routeIncludeEggs', 'routeIncludePerm', 'routeMaxJump',
    'showBigMap', 'bigMapScalePct', 'bigMapOpacity', 'bigMapLabels',
    'showMiniMap', 'showMiniMapRoute', 'miniMapScalePct', 'miniMapOpacity',
    'showHud', 'hudScalePct', 'hudOpacity', 'hudNearest', 'hudMaxRange', 'hudChestCompact',
  }) do
    local v = cfg[k]
    if type(v) == 'number' then
      parts[#parts + 1] = string.format('%s=%.2f', k, v)
    else
      parts[#parts + 1] = k .. '=' .. tostring(v)
    end
  end
  local sig = table.concat(parts, ',')

  if sig ~= lastSig then
    local firstCfg = (lastSig == nil)
    execute(ctx, 'assert(__AZURLUA_WORLD_RADAR_BETA).configure({' .. sig .. '})')
    lastSig = sig
    if firstCfg then return end
  end

  local ok, rows = pcall(execute, ctx, 'local s=assert(__AZURLUA_WORLD_RADAR_BETA);if s.error then error(s.error) end;return s.chestCount or 0,s.dailyChestCount or 0,s.mimicCount or 0,s.dynEggCount or 0,s.fixedEggCount or 0,s.visibleTotal or 0,s.hudActiveCount or 0,s.curMapId or 0,s.routeCount or 0,CS.UnityEngine.Application.isFocused,s.avgMs or 0')
  if ok and rows then
    cachedFocused = (rows[10] ~= false)
    local curMap = tonumber(rows[8]) or 0
    local chests = rows[1] or 0
    local daily = rows[2] or 0
    local mimics = rows[3] or 0
    local dynEggs = rows[4] or 0
    local fixedEggs = rows[5] or 0
    local shownMap = rows[6] or 0
    local shownHud = rows[7] or 0
    local routeCnt = rows[9] or 0
    local status = vis
      and string.format('运行中（箱:%d[日%d+怪%d]｜随机蛋:%d｜路线:%d点｜3D:%d｜%s显隐）', chests, daily, mimics, dynEggs, routeCnt, shownHud, toggleLabel)
      or string.format('已隐藏（箱:%d｜随机蛋:%d｜按 %s 恢复）', chests, dynEggs, toggleLabel)
    if status ~= lastStatus then
      lastStatus = status
      ctx.report('active', status)
    end
  end
end

function mod.on_stop(ctx)
  if environment then
    pcall(execute, ctx, 'local s=__AZURLUA_WORLD_RADAR_BETA;if s then s.dispose() end')
    environment = nil
  end
  return true
end

return mod
