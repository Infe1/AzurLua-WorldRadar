local mod = { manages_status = true }
local bridge = require('bridge')
local hotkey = require('hotkey')

local environment, worldType, probeElapsed, tickElapsed, kiboElapsed, syncElapsed, lastSig, lastStatus, lastKiboSig, lastSyncPayload
local visibleOverride = nil
local cachedFocused = true
local checkToggleKey = hotkey.new()

local TIPS_MIN_FRAMES = 2
local NATIVE_KIBO_RANGE_SQ = 25000000.0 -- 5000m^2 full-map native special Kibo HUD
local nativeHudRecords = {}

local function syncNativeKiboHudRange(g, enable)
  if not g then return end
  if not worldType then
    local ok, wt = pcall(g.find, 'Lens.Gameplay.Modules.Azur', 'AzurWorld')
    if ok and wt then worldType = wt else return end
  end
  local ok1, sm = pcall(g.invoke, worldType, 'get_SpecialMonsterHudManager', {})
  if not ok1 or not sm then return end
  local okh, h = pcall(g.invoke, sm, 'GetHashCode', {})
  local key = (okh and type(h) == 'number') and h or tostring(sm)
  local rec = nativeHudRecords[key]
  if not rec then
    local okr, orig = pcall(g.get, sm, 'm_MainScreenOuterDistanceSqr')
    if not okr or type(orig) ~= 'number' then return end
    rec = { obj = sm, orig = orig }
    nativeHudRecords[key] = rec
  end
  local target = enable and NATIVE_KIBO_RANGE_SQ or rec.orig
  local okc, cur = pcall(g.get, sm, 'm_MainScreenOuterDistanceSqr')
  if okc and type(cur) == 'number' and math.abs(cur - target) > 1.0 then
    pcall(g.set, sm, 'm_MainScreenOuterDistanceSqr', target)
  end
end

local function restoreNativeKiboHudRange(g)
  if not g then return end
  for _, rec in pairs(nativeHudRecords) do
    if rec and rec.obj and type(rec.orig) == 'number' then
      pcall(g.set, rec.obj, 'm_MainScreenOuterDistanceSqr', rec.orig)
    end
  end
  nativeHudRecords = {}
end
local kiboSeen = {}
local lastKiboMap = 0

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

-- Host-side C# reflection scan of AzurWorld.SpecialMonsterHudManager.m_MainScreenTipsTargets
local function scanSpecialKibosHost(g, curMap)
  if curMap ~= lastKiboMap then
    lastKiboMap = curMap
    kiboSeen = {}
  end
  if not worldType then
    local ok, wt = pcall(g.find_type, 'Lens.Gameplay.Modules.Azur.AzurWorld')
    if ok and wt then worldType = wt else return {} end
  end

  local ok1, sm = pcall(g.invoke, worldType, 'get_SpecialMonsterHudManager', {})
  if not ok1 or not sm then
    kiboSeen = {}
    return {}
  end
  local ok2, tips = pcall(g.get, sm, 'm_MainScreenTipsTargets')
  if not ok2 or not tips then
    kiboSeen = {}
    return {}
  end

  local newSeen = {}
  local confirmed = {}
  local okv, vals = pcall(g.invoke, tips, 'get_Values', {})
  if okv and vals then
    local oke, en = pcall(g.invoke, vals, 'GetEnumerator', {})
    if oke and en then
      local guard = 0
      while guard < 64 do
        local okm, mv = pcall(g.invoke, en, 'MoveNext', {})
        if not okm or not mv then break end
        local okc, v = pcall(g.invoke, en, 'get_Current', {})
        if not okc or v == nil then break end
        guard = guard + 1
        local okid, id0 = pcall(g.get, v, 'WorldMapId')
        local wid = okid and tonumber(id0) or nil
        local okp, rp = pcall(g.get, v, 'RefreshPosition')
        if wid and okp and rp then
          local okx, x0 = pcall(g.get, rp, 'x')
          local oky, y0 = pcall(g.get, rp, 'y')
          local okz, z0 = pcall(g.get, rp, 'z')
          local rx, ry, rz = okx and tonumber(x0) or 0, oky and tonumber(y0) or 0, okz and tonumber(z0) or 0
          if rx ~= 0 or rz ~= 0 then
            local cnt = (kiboSeen[wid] or 0) + 1
            newSeen[wid] = cnt
            if cnt >= TIPS_MIN_FRAMES then
              confirmed[#confirmed + 1] = { wid = wid, x = rx, y = ry, z = rz }
            end
          end
        end
      end
    end
  end

  kiboSeen = newSeen
  table.sort(confirmed, function(a, b) return a.wid < b.wid end)
  return confirmed
end

local function serializeKibos(list)
  local parts = {}
  for i = 1, #list do
    local k = list[i]
    parts[i] = string.format('{wid=%d,x=%.3f,y=%.3f,z=%.3f}', k.wid, k.x, k.y, k.z)
  end
  return '{' .. table.concat(parts, ',') .. '}'
end

function mod.on_start(ctx)
  environment = nil
  worldType = nil
  probeElapsed = 0
  tickElapsed = 0
  kiboElapsed = 0
  syncElapsed = 0
  lastSig = nil
  lastKiboSig = nil
  lastSyncPayload = nil
  lastStatus = nil
  visibleOverride = nil
  kiboSeen = {}
  lastKiboMap = 0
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

  tickElapsed = tickElapsed + step
  kiboElapsed = kiboElapsed + step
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
    showSpecialKibo    = ctx.setting('show_special_kibo', true) ~= false,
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
    'visible', 'showSpecialKibo', 'alwaysShowPriority',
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
    execute(ctx, 'assert(__AZURLUA_WORLD_RADAR_BETA).configure({' .. sig .. '})')
    lastSig = sig
  end

  local ok, rows = pcall(execute, ctx, 'local s=assert(__AZURLUA_WORLD_RADAR_BETA);if s.error then error(s.error) end;return s.kiboCount or 0,s.chestCount or 0,s.dailyChestCount or 0,s.mimicCount or 0,s.dynEggCount or 0,s.fixedEggCount or 0,s.visibleTotal or 0,s.hudActiveCount or 0,s.curMapId or 0,s.routeCount or 0,CS.UnityEngine.Application.isFocused,s.avgMs or 0')
  if ok and rows then
    cachedFocused = (rows[11] ~= false)
    local curMap = tonumber(rows[9]) or 0
    -- Persist full-map (5000m) native special Kibo HUD range (auto-restored on hide/off/stop)
    pcall(syncNativeKiboHudRange, ctx.game, (vis ~= false) and (cfg.showSpecialKibo ~= false))
    -- Special Kibos are now scanned natively inside render.lua (refreshSpecialKibos)
    if false and kiboElapsed >= 0.80 then
      kiboElapsed = 0
      local kibos = scanSpecialKibosHost(ctx.game, curMap)
      local ksig = serializeKibos(kibos)
      if ksig ~= lastKiboSig then
        pcall(execute, ctx, 'assert(__AZURLUA_WORLD_RADAR_BETA).setSpecialKibos(' .. ksig .. ',' .. tostring(curMap) .. ')')
        lastKiboSig = ksig
      end
    end

    local kibo = rows[1] or 0
    local chests = rows[2] or 0
    local daily = rows[3] or 0
    local mimics = rows[4] or 0
    local dynEggs = rows[5] or 0
    local fixedEggs = rows[6] or 0
    local shownMap = rows[7] or 0
    local shownHud = rows[8] or 0
    local routeCnt = rows[10] or 0
    local status = vis
      and string.format('运行中（奇波:%d｜箱:%d[日%d+怪%d]｜随机蛋:%d｜路线:%d点｜3D:%d｜%s显隐）', kibo, chests, daily, mimics, dynEggs, routeCnt, shownHud, toggleLabel)
      or string.format('已隐藏（奇波:%d｜箱:%d｜随机蛋:%d｜按 %s 恢复）', kibo, chests, dynEggs, toggleLabel)
    if status ~= lastStatus then
      lastStatus = status
      ctx.report('active', status)
    end
  end
end

function mod.on_stop(ctx)
  pcall(restoreNativeKiboHudRange, ctx.game)
  if environment then
    pcall(execute, ctx, 'local s=__AZURLUA_WORLD_RADAR_BETA;if s then s.dispose() end')
    environment = nil
  end
  return true
end

return mod
