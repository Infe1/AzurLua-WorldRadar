local icons_src = require('icons_str')
return 'local __MY_RADAR_ICONS = (function()\n' .. icons_src .. '\nend)()\n' .. [==[
local prior = rawget(_G, '__AZURLUA_WORLD_RADAR_BETA')
if prior and prior.dispose then pcall(prior.dispose) end

local U = CS.UnityEngine
local UI = CS.UnityEngine.UI
local TMP = CS.TMPro
local Convert = CS.System.Convert
local World = CS.Lens.Gameplay.Modules.Azur.AzurWorld

local MAX_HUD_SLOTS = 16
local TIPS_MIN_FRAMES = 3
local BASE_BIGMAP_SIZE = 46
local BASE_MINIMAP_SIZE = 30
local BASE_HUD_SIZE = 38

-- Exact linear transforms world (x, z) -> imgMap local (mx, my) (< 0.0001px error)
local MAP_TRANSFORMS = {
  [100] = { ax = 3.90095238, bx = -42.910477, az = 3.90095238, bz = 171.641905 },
  [101] = { ax = 3.27680000, bx = -1966.080000, az = 3.27680000, bz = -1966.080000 },
  [200] = { ax = -5.85142857, bx = -2954.971430, az = -5.85142855, bz = -3085.396260 },
}

-- Confirmed teleporters (Waypoints + Teleportable Bosses + Sunford Tower)
local TELEPORTERS = {
  [100] = {
    { name = '狼嚎平原', x = -227.32, y = 137.31, z = -602.82 },
    { name = '倚风林地', x = 294.74, y = 144.77, z = -347.96 },
    { name = '雾叶密林', x = -396.04, y = 166.21, z = -57.11 },
    { name = '缘岩山地', x = 443.44, y = 105.17, z = -106.85 },
    { name = '铁鬃霸主', x = -154.11, y = 103.61, z = -326.54 },
    { name = '森彩灵蝶', x = -301.52, y = 157.44, z = 167.34 },
    { name = '巨刺凶鸟', x = 207.20, y = 275.31, z = 168.60 },
    { name = '角斗蜥', x = 92.29, y = 133.34, z = -477.74 },
    { name = '迹影崖谷', x = -69.12, y = 128.74, z = 456.50 },
    { name = '怯影之翼', x = -700.00, y = 101.54, z = 196.00 },
    { name = '灰石遗迹', x = -355.96, y = 105.64, z = -340.85 },
    { name = '残迹深涧', x = -19.07, y = 121.36, z = -591.02 },
    { name = '沐风小径', x = 103.17, y = 151.10, z = -334.70 },
    { name = '风障山坞', x = 356.80, y = 178.66, z = 26.64 },
    { name = '唤雷遗迹', x = 122.95, y = 102.78, z = 515.04 },
    { name = '帝那图姆', x = -409.62, y = 104.77, z = 381.16 },
    { name = '幽湾白陵', x = -47.93, y = 109.44, z = 733.08 },
    { name = '日渡塔遗迹', x = 621.25, y = 209.01, z = 7.31 },
  },
  [101] = {
    { name = '融冬湖', x = 430.80, y = 241.16, z = 1220.71 },
    { name = '弗利斯城', x = 240.78, y = 246.70, z = 811.93 },
    { name = '雷冠牦', x = 980.68, y = 176.24, z = 1595.89 },
    { name = '迷迹森林', x = 97.63, y = 254.27, z = 313.72 },
    { name = '终战之痕', x = 648.80, y = 243.91, z = 90.41 },
    { name = '炎鬃霸主', x = 551.70, y = 232.71, z = 115.10 },
    { name = '柯瑞夏', x = 347.40, y = 210.28, z = 435.09 },
    { name = '阿玛尔蒂亚', x = 1344.20, y = 171.59, z = 1415.50 },
    { name = '贡多洛镇', x = 648.93, y = 204.56, z = 574.60 },
    { name = '护林员之家', x = 19.89, y = 241.69, z = 1227.06 },
    { name = '缤纷巡游团', x = -33.88, y = 235.67, z = 630.74 },
    { name = '花林幽境', x = -144.14, y = 249.39, z = 89.09 },
    { name = '壬阳关', x = 916.79, y = 245.18, z = -115.85 },
    { name = '执言者祭坛', x = 676.50, y = 289.60, z = 1092.36 },
    { name = '融冬飞瀑', x = 395.66, y = 242.00, z = 1454.79 },
    { name = '瀑布湖', x = 368.74, y = 235.13, z = -155.98 },
    { name = '丰饶谷地', x = -133.79, y = 326.58, z = 1077.22 },
  },
  [200] = {
    { name = '夏露露村', x = -29.11, y = 22.51, z = -61.35 },
  },
}

local function worldToMap(mapId, x, z)
  local tf = MAP_TRANSFORMS[mapId]
  if not tf then return nil, nil end
  return tf.ax * x + tf.bx, tf.az * z + tf.bz
end

-- Priority order for Z-stacking (higher renders on top)
local CAT_PRIO = {
  chest_wood       = 10,
  fixed_egg_normal = 15,
  dyn_egg_normal   = 20,
  chest_iron       = 30,
  dyn_egg_elem     = 40,
  fixed_egg_rare   = 45,
  dyn_egg_rare     = 50,
  chest_gold       = 60,
  chest_mimic      = 68,
  chest_daily      = 70,
  chest_holy       = 80,
  dyn_egg_r4       = 90,
  special_kibo     = 100,
}

-- Egg spawner metadata: name, tier (r4/rare/elem/normal), icon
local EGG_INFO = {
  -- 恩赞 (Map 100) 动态随机蛋
  [550001] = { name = '恩赞普通蛋', tier = 'normal', icon = 'egg_normal' },
  [550002] = { name = '恩赞稀有蛋', tier = 'rare',   icon = 'egg_rare' },
  [550003] = { name = '火蛋',       tier = 'elem',   icon = 'egg_huo' },
  [550004] = { name = '水蛋',       tier = 'elem',   icon = 'egg_shui' },
  [550005] = { name = '冰蛋',       tier = 'elem',   icon = 'egg_bing' },
  [550006] = { name = '风蛋',       tier = 'elem',   icon = 'egg_feng' },
  [550007] = { name = '木蛋',       tier = 'elem',   icon = 'egg_mu' },
  [550008] = { name = '地蛋',       tier = 'elem',   icon = 'egg_di' },
  [550009] = { name = '雷蛋',       tier = 'elem',   icon = 'egg_lei' },
  [550010] = { name = '光蛋',       tier = 'elem',   icon = 'egg_guang' },
  [550011] = { name = '暗蛋',       tier = 'elem',   icon = 'egg_an' },
  [550012] = { name = '灼华之蛋',   tier = 'r4',     icon = 'egg_r4_huo' },
  [550013] = { name = '炽炎之蛋',   tier = 'r4',     icon = 'egg_r4_huo' },
  [550014] = { name = '宝蓝之蛋',   tier = 'r4',     icon = 'egg_r4_shui' },
  [550015] = { name = '绒雪之蛋',   tier = 'r4',     icon = 'egg_r4_bing' },
  [550016] = { name = '风翼之蛋',   tier = 'r4',     icon = 'egg_r4_feng' },
  [550017] = { name = '雷光之蛋',   tier = 'r4',     icon = 'egg_r4_lei' },

  -- 丰壤 (Map 101) 动态随机蛋
  [550018] = { name = '丰壤普通蛋', tier = 'normal', icon = 'egg_normal' },
  [550019] = { name = '丰壤稀有蛋', tier = 'rare',   icon = 'egg_rare' },
  [550020] = { name = '火蛋',       tier = 'elem',   icon = 'egg_huo' },
  [550021] = { name = '水蛋',       tier = 'elem',   icon = 'egg_shui' },
  [550022] = { name = '冰蛋',       tier = 'elem',   icon = 'egg_bing' },
  [550023] = { name = '风蛋',       tier = 'elem',   icon = 'egg_feng' },
  [550024] = { name = '木蛋',       tier = 'elem',   icon = 'egg_mu' },
  [550025] = { name = '地蛋',       tier = 'elem',   icon = 'egg_di' },
  [550026] = { name = '雷蛋',       tier = 'elem',   icon = 'egg_lei' },
  [550027] = { name = '光蛋',       tier = 'elem',   icon = 'egg_guang' },
  [550028] = { name = '暗蛋',       tier = 'elem',   icon = 'egg_an' },
  [550029] = { name = '灼华之蛋',   tier = 'r4',     icon = 'egg_r4_huo' },
  [550030] = { name = '炽炎之蛋',   tier = 'r4',     icon = 'egg_r4_huo' },
  [550031] = { name = '宝蓝之蛋',   tier = 'r4',     icon = 'egg_r4_shui' },
  [550032] = { name = '绒雪之蛋',   tier = 'r4',     icon = 'egg_r4_bing' },
  [550033] = { name = '风翼之蛋',   tier = 'r4',     icon = 'egg_r4_feng' },
  [550034] = { name = '雷光之蛋',   tier = 'r4',     icon = 'egg_r4_lei' },

  -- 固定品种蛋
  [551100] = { name = '苗鸡蛋',     tier = 'normal', icon = 'egg_mu' },
  [551101] = { name = '风灵仔蛋',   tier = 'normal', icon = 'egg_feng' },
  [551102] = { name = '冰灵仔蛋',   tier = 'normal', icon = 'egg_bing' },
  [551103] = { name = '木灵仔蛋',   tier = 'normal', icon = 'egg_mu' },
  [551104] = { name = '小浮蝶蛋',   tier = 'normal', icon = 'egg_feng' },
  [551105] = { name = '雾粘蛙蛋',   tier = 'normal', icon = 'egg_an' },
  [551106] = { name = '火花雀蛋',   tier = 'normal', icon = 'egg_huo' },
  [551107] = { name = '红宝虫蛋',   tier = 'normal', icon = 'egg_huo' },
  [551108] = { name = '岩甲蜥蛋',   tier = 'normal', icon = 'egg_di' },
  [551109] = { name = '菇噜噜蛋',   tier = 'normal', icon = 'egg_an' },
  [551110] = { name = '小雪狼蛋',   tier = 'normal', icon = 'egg_bing' },
  [551111] = { name = '风灵苞蛋',   tier = 'normal', icon = 'egg_feng' },
  [551112] = { name = '柔风鹰蛋',   tier = 'normal', icon = 'egg_feng' },
  [551113] = { name = '目绒兔蛋',   tier = 'normal', icon = 'egg_guang' },
  [551114] = { name = '火灵仔蛋',   tier = 'normal', icon = 'egg_huo' },
  [551115] = { name = '焰羊羊蛋',   tier = 'normal', icon = 'egg_huo' },
  [551116] = { name = '滚地犰蛋',   tier = 'normal', icon = 'egg_huo' },
  [551117] = { name = '焰翎龙蛋',   tier = 'normal', icon = 'egg_huo' },
  [551118] = { name = '雷灵仔蛋',   tier = 'normal', icon = 'egg_lei' },
  [551119] = { name = '雷灵苞蛋',   tier = 'normal', icon = 'egg_lei' },
  [551120] = { name = '木灵苞蛋',   tier = 'normal', icon = 'egg_mu' },
  [551121] = { name = '水灵仔蛋',   tier = 'normal', icon = 'egg_shui' },
  [551122] = { name = '水岩灵蛋',   tier = 'normal', icon = 'egg_shui' },
  [551123] = { name = '兔耳鳐蛋',   tier = 'normal', icon = 'egg_shui' },
  [551124] = { name = '布鲁达蛋',   tier = 'normal', icon = 'egg_shui' },
  [551126] = { name = '库库蛋',     tier = 'rare',   icon = 'egg_r4_feng' },
  [551127] = { name = '铁球蜥蛋',   tier = 'normal', icon = 'egg_di' },
  [551128] = { name = '加多利蛋',   tier = 'normal', icon = 'egg_di' },
  [551129] = { name = '呼姆猴蛋',   tier = 'normal', icon = 'egg_lei' },
  [551130] = { name = '猪古力蛋',   tier = 'normal', icon = 'egg_di' },
  [551131] = { name = '竖耳蝠蛋',   tier = 'normal', icon = 'egg_an' },
  [551132] = { name = '小暮鸮蛋',   tier = 'normal', icon = 'egg_an' },
  [551133] = { name = '哈加蛋',     tier = 'normal', icon = 'egg_feng' },
  [551134] = { name = '叶冠驼蛋',   tier = 'normal', icon = 'egg_mu' },
  [551135] = { name = '嘟噜蛋',     tier = 'normal', icon = 'egg_di' },
  [551136] = { name = '驮驮龙蛋',   tier = 'normal', icon = 'egg_guang' },

  -- 特殊/固定非随机蛋
  [552001] = { name = '神秘奇波蛋', tier = 'r4',     icon = 'egg_mystery' },
  [552002] = { name = '火蛋',       tier = 'elem',   icon = 'egg_huo' },
  [552003] = { name = '水蛋',       tier = 'elem',   icon = 'egg_shui' },
  [552004] = { name = '冰蛋',       tier = 'elem',   icon = 'egg_bing' },
  [552005] = { name = '风蛋',       tier = 'elem',   icon = 'egg_feng' },
  [552006] = { name = '木蛋',       tier = 'elem',   icon = 'egg_mu' },
  [552007] = { name = '地蛋',       tier = 'elem',   icon = 'egg_di' },
  [552008] = { name = '雷蛋',       tier = 'elem',   icon = 'egg_lei' },
  [552009] = { name = '光蛋',       tier = 'elem',   icon = 'egg_guang' },
  [552010] = { name = '暗蛋',       tier = 'elem',   icon = 'egg_an' },
  [552012] = { name = '火花雀蛋',   tier = 'normal', icon = 'egg_huo' },
  [552013] = { name = '柔风鹰蛋',   tier = 'normal', icon = 'egg_feng' },
}

-- True chest objectType codes in TDWorldSpawnerTable:
-- 30 = 神圣/暗黑宝箱, 32 = 木质宝箱, 33 = 银质宝箱(含日常50060/50062), 34 = 铁质宝箱, 35 = 金质宝箱
-- Explicitly excluded: 52 = 宝箱怪-银(50022), 53 = 99105
local REAL_CHEST_OBJTYPES = { [30] = true, [32] = true, [33] = true, [34] = true, [35] = true }
local _spawnerMetaCache = {}

local function getSpawnerMeta(sp)
  if type(sp) ~= 'number' then return nil end
  local cached = _spawnerMetaCache[sp]
  if cached ~= nil then return cached ~= false and cached or nil end
  local meta = false
  pcall(function()
    local row = CS.Azur.Gameplay.Table.TDWorldSpawnerTable.GetData(sp)
    if row ~= nil then
      local nm = tostring(row.name or ''):gsub(': %-?%d+$', '')
      local ot = tonumber(row.objectType) or tonumber(row.type) or 0
      meta = { name = nm, objType = ot }
    end
  end)
  _spawnerMetaCache[sp] = meta
  return meta ~= false and meta or nil
end

local function isEggSpawnerId(sp)
  if type(sp) ~= 'number' or sp == 550000 then return false end
  if EGG_INFO[sp] then return true end
  return sp >= 550001 and sp <= 552999
end

local function getEggInfo(sp)
  local cached = EGG_INFO[sp]
  if cached then return cached end
  local info = { name = '奇波蛋', tier = 'normal', icon = 'egg_normal' }
  local meta = getSpawnerMeta(sp)
  if meta and meta.name ~= '' and meta.name ~= '0' then
    info.name = meta.name
    if meta.name:find('闪耀') or meta.name:find('神秘') or meta.name:find('星彩') or meta.name:find('恒光') then
      info.tier = 'r4'
      info.icon = 'egg_mystery'
    elseif meta.name:find('稀有') then
      info.tier = 'rare'
      info.icon = 'egg_rare'
    end
  end
  EGG_INFO[sp] = info
  return info
end

local state = {
  visible = true,
  showSpecialKibo = true,
  alwaysShowPriority = true,
  showChestDaily = true,
  showChestMimic = true,
  showChestHoly = true,
  showChestGold = true,
  showChestIron = true,
  showChestWood = true,
  showDynEggR4 = true,
  showDynEggRare = true,
  showDynEggElem = true,
  showElemHuo = true,
  showElemShui = true,
  showElemBing = true,
  showElemFeng = true,
  showElemMu = true,
  showElemDi = true,
  showElemLei = true,
  showElemGuang = true,
  showElemAn = true,
  showDynEggNormal = false,
  showFixedEggRare = true,
  showFixedEggNormal = false,
  routeEnabled = true,
  routeIncludeDaily = true,
  routeIncludeEggs = true,
  routeIncludePerm = false,
  routeMaxJump = 450,
  showBigMap = true,
  bigMapScalePct = 100,
  bigMapOpacity = 0.95,
  bigMapLabels = true,
  showMiniMap = true,
  showMiniMapRoute = true,
  miniMapScalePct = 100,
  miniMapOpacity = 0.90,
  showHud = true,
  hudScalePct = 100,
  hudOpacity = 0.90,
  hudNearest = 8,
  hudMaxRange = 2000,
  hudChestCompact = false,

  attached = false,
  disposed = false,
  error = nil,
  root = nil,
  canvasGroup = nil,
  slots = {},
  bigTracker = nil,
  sprites = {},
  whiteSprite = nil,
  font = nil,
  colors = nil,
  mapContainers = {},

  lastScan = -10,
  lastLogicTick = -10,
  lastMapScan = -10,
  lastFallbackMapScan = -100,
  lastMapPinSync = -10,
  lastRouteTick = -10,
  lastRoutePx = nil,
  lastRoutePz = nil,
  curMapId = 0,
  dataVersion = 0,
  lastFilteredSig = '',
  staticCacheMap = 0,
  staticCache = {},
  visCompCache = {},
  stackGroup = nil,
  stackGroupResolved = false,

  worldItems = {},
  kiboItems = {},
  filteredItems = {},
  routeItems = {},
  routeCount = 0,
  routeNextId = nil,
  routeNeedTp = false,
  routeNextTp = nil,
  pendingTpTargetId = nil,
  pendingTpPos = nil,
  pendingTpItem = nil,
  postTpSettleAt = nil,
  cachedHud = {},

  kiboCount = 0,
  chestCount = 0,
  dailyChestCount = 0,
  mimicCount = 0,
  dynEggCount = 0,
  fixedEggCount = 0,
  visibleTotal = 0,
  hudActiveCount = 0,
}

local function alive(o)
  return o ~= nil and L_CommonUtil.isValid(o)
end

local function makeFallbackSprite(size, r0, g0, b0)
  local tex = U.Texture2D(size, size, U.TextureFormat.RGBA32, false)
  tex.filterMode = U.FilterMode.Bilinear
  tex.wrapMode = U.TextureWrapMode.Clamp
  local clear = U.Color(0, 0, 0, 0)
  local border = U.Color(0.08, 0.10, 0.14, 0.96)
  local fill = U.Color(r0, g0, b0, 0.98)
  local c = size * 0.5
  local rOut = (size * 0.44) ^ 2
  local rIn = (size * 0.34) ^ 2
  for y = 0, size - 1 do
    for x = 0, size - 1 do
      local d2 = (x + 0.5 - c) ^ 2 + (y + 0.5 - c) ^ 2
      if d2 <= rIn then tex:SetPixel(x, y, fill)
      elseif d2 <= rOut then tex:SetPixel(x, y, border)
      else tex:SetPixel(x, y, clear) end
    end
  end
  tex:Apply()
  return U.Sprite.Create(tex, U.Rect(0, 0, size, size), U.Vector2(0.5, 0.5), 100)
end

local function loadPngSprite(b64, fr, fg, fb)
  if type(b64) == 'string' and #b64 > 16 then
    local ok, sp = pcall(function()
      local bytes = Convert.FromBase64String(b64)
      local tex = U.Texture2D(2, 2, U.TextureFormat.RGBA32, false)
      local loaded = false
      if U.ImageConversion and U.ImageConversion.LoadImage then
        loaded = U.ImageConversion.LoadImage(tex, bytes)
      end
      if not loaded and tex.LoadImage then
        loaded = tex:LoadImage(bytes)
      end
      if loaded and tex.width >= 8 and tex.height >= 8 then
        tex.filterMode = U.FilterMode.Bilinear
        tex.wrapMode = U.TextureWrapMode.Clamp
        return U.Sprite.Create(tex, U.Rect(0, 0, tex.width, tex.height), U.Vector2(0.5, 0.5), 100)
      end
      U.Object.Destroy(tex)
      return nil
    end)
    if ok and alive(sp) then return sp end
  end
  return makeFallbackSprite(32, fr, fg, fb)
end

local function buildSprites()
  if not state.colors then
    state.colors = {
      special_kibo     = U.Color(1.00, 0.42, 0.92, 1.0),
      chest_daily      = U.Color(0.86, 0.58, 1.00, 1.0),
      chest_mimic      = U.Color(1.00, 0.45, 0.36, 1.0),
      chest_holy       = U.Color(1.00, 0.88, 0.28, 1.0),
      chest_gold       = U.Color(1.00, 0.78, 0.34, 1.0),
      chest_iron       = U.Color(0.54, 0.84, 1.00, 1.0),
      chest_wood       = U.Color(0.86, 0.88, 0.92, 1.0),
      dyn_egg_r4       = U.Color(1.00, 0.86, 0.24, 1.0),
      dyn_egg_rare     = U.Color(0.84, 0.58, 1.00, 1.0),
      dyn_egg_elem     = U.Color(0.72, 0.90, 1.00, 1.0),
      dyn_egg_normal   = U.Color(0.90, 0.93, 0.98, 1.0),
      fixed_egg_rare   = U.Color(0.62, 0.94, 0.84, 1.0),
      fixed_egg_normal = U.Color(0.82, 0.86, 0.92, 1.0),
      white            = U.Color(1.00, 1.00, 1.00, 1.0),
    }
  end
  if alive(state.sprites.egg_normal) then return end
  -- Procedural cyan teleport diamond + ring sprite
  do
    local sz = 48
    local tex = U.Texture2D(sz, sz, U.TextureFormat.RGBA32, false)
    tex.filterMode = U.FilterMode.Bilinear
    tex.wrapMode = U.TextureWrapMode.Clamp
    local clear = U.Color(0, 0, 0, 0)
    local dark = U.Color(0.05, 0.08, 0.14, 0.94)
    local cyan = U.Color(0.28, 0.94, 1.00, 1.0)
    local bright = U.Color(0.85, 0.99, 1.00, 1.0)
    local c = sz * 0.5
    for y = 0, sz - 1 do
      for x = 0, sz - 1 do
        local dx, dy = x + 0.5 - c, y + 0.5 - c
        local r = math.sqrt(dx * dx + dy * dy)
        local md = math.abs(dx) + math.abs(dy)
        if md <= 8.5 then tex:SetPixel(x, y, bright)
        elseif md <= 12.5 then tex:SetPixel(x, y, cyan)
        elseif r >= 15.5 and r <= 19.5 then tex:SetPixel(x, y, cyan)
        elseif r <= 21.5 then tex:SetPixel(x, y, dark)
        else tex:SetPixel(x, y, clear) end
      end
    end
    tex:Apply()
    state.sprites.teleport_next = U.Sprite.Create(tex, U.Rect(0, 0, sz, sz), U.Vector2(0.5, 0.5), 100)
  end
  local ic = __MY_RADAR_ICONS or {}
  local keys = {
    'special_kibo', 'special_kibo_qmark',
    'chest_daily', 'chest_mimic', 'chest_holy', 'chest_gold', 'chest_iron', 'chest_wood',
    'egg_normal', 'egg_rare', 'egg_mystery',
    'egg_huo', 'egg_shui', 'egg_bing', 'egg_feng', 'egg_mu', 'egg_di', 'egg_lei', 'egg_guang', 'egg_an',
    'egg_r4_huo', 'egg_r4_shui', 'egg_r4_bing', 'egg_r4_feng', 'egg_r4_lei',
    'arrow',
  }
  for _, k in ipairs(keys) do
    local fr, fg, fb = 0.85, 0.85, 0.95
    if k == 'special_kibo' then fr, fg, fb = 1.0, 0.35, 0.88
    elseif k:find('r4') or k == 'egg_mystery' or k == 'chest_holy' then fr, fg, fb = 1.0, 0.84, 0.22
    elseif k == 'chest_daily' or k == 'egg_rare' then fr, fg, fb = 0.82, 0.52, 1.0 end
    state.sprites[k] = loadPngSprite(ic[k], fr, fg, fb)
  end
end

local function findNativeSprite(name)
  local ok, found = pcall(function()
    local arr = U.Resources.FindObjectsOfTypeAll(typeof(U.Sprite))
    if not arr then return nil end
    for i = 0, arr.Length - 1 do
      local sp = arr[i]
      if sp ~= nil and sp.name == name then return sp end
    end
    return nil
  end)
  return (ok and alive(found)) and found or nil
end

local function getSprite(key)
  buildSprites()
  return state.sprites[key] or state.sprites.egg_normal
end

local function findGameFont()
  if alive(state.font) then return state.font end
  local page = C_UIMgr and C_UIMgr.GetPage and C_UIMgr.GetPage('pageMainCity')
  if page and alive(page.gameObject) then
    local txts = page.gameObject:GetComponentsInChildren(typeof(TMP.TMP_Text), true)
    if txts and txts.Length > 0 then
      for i = 0, txts.Length - 1 do
        local t = txts[i]
        if alive(t) and alive(t.font) then
          state.font = t.font
          return state.font
        end
      end
    end
  end
  local okAll, allTxts = pcall(function() return U.Object.FindObjectsOfType(typeof(TMP.TMP_Text)) end)
  if okAll and allTxts and allTxts.Length > 0 then
    for i = 0, allTxts.Length - 1 do
      local t = allTxts[i]
      if alive(t) and alive(t.font) then
        state.font = t.font
        return state.font
      end
    end
  end
  return nil
end

local function getCurrentMapId()
  local ok, wid = pcall(function() return World.proxyCenter.curWorldId end)
  if ok and type(wid) == 'number' and wid > 0 then
    if wid >= 100000 then return math.floor(wid / 1000) end
    return wid
  end
  local ok2, sid = pcall(function() return World.areaManager.curAreaState._sceneId end)
  if ok2 and type(sid) == 'number' and sid > 0 then
    if sid >= 100000 then return math.floor(sid / 1000) end
    return sid
  end
  return nil
end

local BF = CS.System.Reflection.BindingFlags
local ALL_FLAGS = BF.Public | BF.NonPublic | BF.Instance
local _fieldCache = {}

local function getMemberFast(obj, name)
  if obj == nil then return nil end
  local t = obj:GetType()
  local key = tostring(t.FullName) .. '|' .. name
  local entry = _fieldCache[key]
  if entry == nil then
    local cur = t
    while cur ~= nil do
      local f = cur:GetField(name, ALL_FLAGS)
      if f ~= nil then entry = { kind = 'f', info = f }; break end
      local p = cur:GetProperty(name, ALL_FLAGS)
      if p ~= nil and p.CanRead and p:GetIndexParameters().Length == 0 then entry = { kind = 'p', info = p }; break end
      cur = cur.BaseType
    end
    if entry == nil then entry = false end
    _fieldCache[key] = entry
  end
  if not entry then return nil end
  if entry.kind == 'f' then
    local ok, v = pcall(function() return entry.info:GetValue(obj) end)
    return ok and v or nil
  else
    local ok, v = pcall(function() return entry.info:GetValue(obj, nil) end)
    return ok and v or nil
  end
end

local function isItemEnabled(it)
  local cat = it.cat
  if cat == 'special_kibo' then return state.showSpecialKibo
  elseif cat == 'chest_daily' then return state.showChestDaily
  elseif cat == 'chest_mimic' then return state.showChestMimic
  elseif cat == 'chest_holy' then return state.showChestHoly
  elseif cat == 'chest_gold' then return state.showChestGold
  elseif cat == 'chest_iron' then return state.showChestIron
  elseif cat == 'chest_wood' then return state.showChestWood
  elseif cat == 'dyn_egg_r4' then return state.showDynEggR4
  elseif cat == 'dyn_egg_rare' then return state.showDynEggRare
  elseif cat == 'dyn_egg_elem' then
    if not state.showDynEggElem then return false end
    local ic = it.icon
    if ic == 'egg_huo' then return state.showElemHuo
    elseif ic == 'egg_shui' then return state.showElemShui
    elseif ic == 'egg_bing' then return state.showElemBing
    elseif ic == 'egg_feng' then return state.showElemFeng
    elseif ic == 'egg_mu' then return state.showElemMu
    elseif ic == 'egg_di' then return state.showElemDi
    elseif ic == 'egg_lei' then return state.showElemLei
    elseif ic == 'egg_guang' then return state.showElemGuang
    elseif ic == 'egg_an' then return state.showElemAn
    end
    return true
  elseif cat == 'dyn_egg_normal' then return state.showDynEggNormal
  elseif cat == 'fixed_egg_rare' then return state.showFixedEggRare
  elseif cat == 'fixed_egg_normal' then return state.showFixedEggNormal
  end
  return false
end

local function isRouteEligible(it)
  local cat = it.cat
  if cat == 'special_kibo' then return true
  elseif cat == 'chest_daily' or cat == 'chest_mimic' then return state.routeIncludeDaily
  elseif it.kind == 'dyn_egg' or it.kind == 'fixed_egg' then return state.routeIncludeEggs
  elseif it.kind == 'chest' then return state.routeIncludePerm
  end
  return false
end

local function dist2D(ax, az, bx, bz)
  local dx, dz = ax - bx, az - bz
  return math.sqrt(dx * dx + dz * dz)
end

local function findBestTeleporter(mapId, tx, tz)
  local tps = TELEPORTERS[mapId]
  if not tps then return nil, 1e18 end
  local best, bestD = nil, 1e18
  for i = 1, #tps do
    local tp = tps[i]
    local d = dist2D(tp.x, tp.z, tx, tz)
    if d < bestD then bestD = d; best = tp end
  end
  return best, bestD
end

local function rebuildRoute(px, pz)
  if not state.routeEnabled then
    state.routeItems = {}
    state.routeCount = 0
    state.routeNextId = nil
    state.routeNeedTp = false
    state.routeNextTp = nil
    return
  end
  local cands = {}
  for _, it in ipairs(state.filteredItems) do
    if it.mx and it.my and isRouteEligible(it) then
      cands[#cands + 1] = it
    end
  end
  local n = #cands
  if n == 0 then
    state.routeItems = {}
    state.routeCount = 0
    state.routeNextId = nil
    state.routeNeedTp = false
    state.routeNextTp = nil
    return
  end

  local sx = px or cands[1].x
  local sz = pz or cands[1].z

  -- Helper: check if reaching target from (px, pz) would recommend a teleporter
  local function targetNeedsTp(it)
    if not (px and pz and state.curMapId > 0) then return false end
    local directD = dist2D(px, pz, it.x, it.z)
    if directD <= 160 then return false end
    local bestTp, tpD = findBestTeleporter(state.curMapId, it.x, it.z)
    return bestTp ~= nil and (tpD + 60 < directD) and dist2D(px, pz, bestTp.x, bestTp.z) > 80
  end

  -- Check if user just landed at the teleporter we recommended for pendingTpTargetId
  local lockedFirstIdx = nil
  if state.pendingTpTargetId and state.pendingTpPos and px and pz then
    if dist2D(px, pz, state.pendingTpPos.x, state.pendingTpPos.z) <= 120 then
      for i = 1, n do
        if cands[i].id == state.pendingTpTargetId then
          lockedFirstIdx = i
          break
        end
      end
      if not lockedFirstIdx then
        state.pendingTpTargetId = nil
        state.pendingTpPos = nil
      end
    end
  end

  -- Nearest-Neighbor greedy initial tour (step 1 prefers locked teleport target or nearby no-TP targets)
  local used = {}
  local order = {}
  local cx, cz = sx, sz
  for step = 1, n do
    local bestI = nil
    if step == 1 and lockedFirstIdx then
      bestI = lockedFirstIdx
    else
      local bestD = 1e18
      local hasNoTp = false
      if step == 1 and px and pz then
        for i = 1, n do
          if not targetNeedsTp(cands[i]) then hasNoTp = true; break end
        end
      end
      for i = 1, n do
        if not used[i] then
          local it = cands[i]
          if step ~= 1 or (not hasNoTp) or (not targetNeedsTp(it)) or it.cat == 'special_kibo' then
            local d = dist2D(cx, cz, it.x, it.z)
            if it.cat == 'special_kibo' then d = d * 0.25 end
            if d < bestD then bestD = d; bestI = i end
          end
        end
      end
    end
    used[bestI] = true
    order[step] = cands[bestI]
    cx, cz = cands[bestI].x, cands[bestI].z
  end

  -- 2-opt local refinement (open path from player)
  if n >= 4 and n <= 160 then
    local improved = true
    local passes = 0
    while improved and passes < 30 do
      improved = false
      passes = passes + 1
      -- Keep order[1] locked to the strictly nearest target (never let 2-opt flip it to a far-away point after teleporting)
      for i = 2, n - 1 do
        local ax = order[i - 1].x
        local az = order[i - 1].z
        local bx, bz = order[i].x, order[i].z
        for j = i + 1, n do
          local cx2, cz2 = order[j].x, order[j].z
          local dOld = dist2D(ax, az, bx, bz)
          local dNew = dist2D(ax, az, cx2, cz2)
          if j < n then
            local dx2, dz2 = order[j + 1].x, order[j + 1].z
            dOld = dOld + dist2D(cx2, cz2, dx2, dz2)
            dNew = dNew + dist2D(bx, bz, dx2, dz2)
          end
          if dNew + 0.5 < dOld then
            local l, r = i, j
            while l < r do
              order[l], order[r] = order[r], order[l]
              l = l + 1; r = r - 1
            end
            bx, bz = order[i].x, order[i].z
            improved = true
          end
        end
      end
    end
  end

  state.routeItems = order
  state.routeCount = #order
  state.routeNextId = order[1] and order[1].id or nil
  state.routeNeedTp = false
  state.routeNextTp = nil
  if order[1] and px and pz and state.curMapId > 0 then
    local first = order[1]
    local directD = dist2D(px, pz, first.x, first.z)
    local bestTp, tpToFirst = findBestTeleporter(state.curMapId, first.x, first.z)
    if bestTp and directD > 160 and (tpToFirst + 60 < directD) and dist2D(px, pz, bestTp.x, bestTp.z) > 80 then
      local tmx, tmy = worldToMap(state.curMapId, bestTp.x, bestTp.z)
      if tmx and tmy then
        state.routeNeedTp = true
        state.routeNextTp = { name = bestTp.name, x = bestTp.x, y = bestTp.y, z = bestTp.z, mx = tmx, my = tmy }
        state.pendingTpTargetId = first.id
        state.pendingTpPos = { x = bestTp.x, z = bestTp.z }
        state.pendingTpItem = first
      end
    end
  end
  state.lastMapPinSync = -10
end

local function jsonEsc(s)
  return tostring(s or ''):gsub('\\', '\\\\'):gsub('"', '\\"')
end

function state.exportSyncJson()
  local mid = state.curMapId or 0
  if mid <= 0 then return '' end
  local dynParts = {}
  for _, it in ipairs(state.worldItems) do
    if it.cat == 'chest_daily' or it.cat == 'chest_mimic' or it.kind == 'dyn_egg' then
      dynParts[#dynParts + 1] = string.format(
        '{"id":%d,"sp":%d,"cat":"%s","name":"%s","x":%.3f,"y":%.3f,"z":%.3f,"rt":%d,"lit":%d}',
        tonumber(it.id) or 0, tonumber(it.spawner) or 0,
        jsonEsc(it.cat), jsonEsc(it.name), it.x or 0, it.y or 0, it.z or 0,
        tonumber(it.nextRefreshTime) or 0, tonumber(it.lastInteractTime) or 0
      )
    end
  end
  local routeParts = {}
  if state.routeEnabled then
    for _, it in ipairs(state.routeItems) do
      routeParts[#routeParts + 1] = string.format(
        '{"id":%d,"cat":"%s","name":"%s","x":%.3f,"y":%.3f,"z":%.3f}',
        tonumber(it.id) or 0, jsonEsc(it.cat), jsonEsc(it.name), it.x or 0, it.y or 0, it.z or 0
      )
    end
  end
  return string.format(
    '{"mapId":%d,"routeMaxJump":%d,"liveDynamic":[%s],"route":[%s]}',
    mid, state.routeMaxJump or 450,
    table.concat(dynParts, ','), table.concat(routeParts, ',')
  )
end

local function rebuildFiltered(forceDirty)
  local out = {}
  local idParts = {}
  for _, it in ipairs(state.worldItems) do
    if isItemEnabled(it) then
      out[#out + 1] = it
      idParts[#idParts + 1] = tostring(it.id)
    end
  end
  if state.showSpecialKibo then
    for _, it in ipairs(state.kiboItems) do
      out[#out + 1] = it
      idParts[#idParts + 1] = 'k' .. tostring(it.id)
    end
  end
  state.filteredItems = out
  state.visibleTotal = #out
  local sig = tostring(state.curMapId or 0) .. ':' .. tostring(state.routeEnabled) .. ':' .. tostring(state.showMiniMapRoute) .. ':' .. tostring(state.bigMapLabels) .. ':' .. table.concat(idParts, ',')
  if forceDirty or sig ~= state.lastFilteredSig then
    state.lastFilteredSig = sig
    state.dataVersion = (state.dataVersion or 0) + 1
    state.lastLogicTick = -10
    state.lastMapPinSync = -10
    state.lastRouteTick = -10
  end
end

-- ============================================================
-- 1A. SPECIAL KIBO RECEIVER (FED BY HOST-SIDE C# REFLECTION)
-- ============================================================
state.lastKiboScan = -10
state.kiboSeen = {}
state.lastKiboMap = 0
state.lastKiboSig = ''
state.kiboMemLoaded = false
state.kiboMem = {}

local function getKiboMemPath()
  local ok, base = pcall(function() return U.Application.persistentDataPath end)
  if ok and type(base) == 'string' and #base > 0 then
    return base .. '/world_radar_kibo_mem.txt'
  end
  return nil
end

local function loadKiboMem()
  if state.kiboMemLoaded then return end
  state.kiboMemLoaded = true
  local path = getKiboMemPath()
  if not path then return end
  pcall(function()
    local f = io.open(path, 'r')
    if not f then return end
    local nowSec = os.time()
    for line in f:lines() do
      local m, wid, x, y, z, iv, nrt, ts = line:match('^(%d+)|(%d+)|([%-%d%.]+)|([%-%d%.]+)|([%-%d%.]+)|(%d+)|(%d+)|(%d+)$')
      if m and wid then
        m, wid = tonumber(m), tonumber(wid)
        x, y, z = tonumber(x), tonumber(y), tonumber(z)
        iv, nrt, ts = (tonumber(iv) == 1), tonumber(nrt) or 0, tonumber(ts) or 0
        local expired = (nrt > 0 and nowSec >= nrt) or (nrt == 0 and nowSec - ts > 21600)
        if not expired then
          state.kiboMem[m] = state.kiboMem[m] or {}
          state.kiboMem[m][wid] = { wid = wid, x = x, y = y, z = z, isVariant = iv, nrt = nrt, ts = ts, missNear = 0 }
        end
      end
    end
    f:close()
  end)
end

local function saveKiboMem()
  local path = getKiboMemPath()
  if not path then return end
  pcall(function()
    local lines = {}
    for m, bucket in pairs(state.kiboMem) do
      for wid, rec in pairs(bucket) do
        lines[#lines + 1] = string.format('%d|%d|%.2f|%.2f|%.2f|%d|%d|%d',
          m, wid, rec.x or 0, rec.y or 0, rec.z or 0, rec.isVariant and 1 or 0, rec.nrt or 0, rec.ts or 0)
      end
    end
    local f = io.open(path, 'w')
    if f then
      f:write(table.concat(lines, '\n') .. (#lines > 0 and '\n' or ''))
      f:close()
    end
  end)
end

local function refreshSpecialKibos(now, curMap)
  if now - (state.lastKiboScan or -10) < 1.0 then return end
  state.lastKiboScan = now
  loadKiboMem()
  if curMap ~= state.lastKiboMap then
    state.lastKiboMap = curMap
    state.kiboSeen = {}
  end
  local liveByWid = {}
  local newSeen = {}
  local srvData = nil
  local memDirty = false
  local nowSec = os.time()
  pcall(function()
    local sm = World and World.SpecialMonsterHudManager
    if not sm then return end
    local outerSq = tonumber(getMemberFast(sm, 'm_MainScreenOuterDistanceSqr'))
    if outerSq and outerSq > 0 then
      state.nativeKiboOuterDist = math.sqrt(outerSq) + 8.0
    end
    local smap = World and World.service and World.service.map
    local mServer = smap and getMemberFast(smap, 'm_Server')
    srvData = mServer and getMemberFast(mServer, 'm_ObjectServerDatas')
    local tips = getMemberFast(sm, 'm_MainScreenTipsTargets')
    if not tips then return end
    local it = tips:GetEnumerator()
    while it:MoveNext() do
      local v = it.Current.Value
      if v ~= nil then
        local wid = tonumber(v.WorldMapId)
        local rp2 = v.RefreshPosition
        if wid and rp2 then
          local rx, ry, rz = tonumber(rp2.x) or 0, tonumber(rp2.y) or 0, tonumber(rp2.z) or 0
          if rx ~= 0 or rz ~= 0 then
            local stStr = ''
            pcall(function() stStr = tostring(v.State or '') end)
            local nativeShown = (stStr ~= '' and not stStr:find('Outside', 1, true))
            local isVariant = false
            local nrt = 0
            if srvData then
              pcall(function()
                local sd = srvData[wid]
                if sd then
                  nrt = tonumber(sd.nextRefreshTime) or 0
                  local sync = getMemberFast(sd, '_syncData')
                  if sync then
                    local st = tonumber(getMemberFast(sync, '<SpecialType>k__BackingField')) or 0
                    local cid = tonumber(getMemberFast(sync, '<ColorfulId>k__BackingField')) or 0
                    if st > 0 or cid > 0 then isVariant = true end
                  end
                end
              end)
            end
            local cnt = (state.kiboSeen[wid] or 0) + 1
            newSeen[wid] = cnt
            if cnt >= 2 then
              liveByWid[wid] = { wid = wid, x = rx, y = ry, z = rz, nativeShown = nativeShown, isVariant = isVariant }
              if curMap > 0 then
                state.kiboMem[curMap] = state.kiboMem[curMap] or {}
                local prev = state.kiboMem[curMap][wid]
                if (not prev) or math.abs(prev.x - rx) > 1.0 or math.abs(prev.z - rz) > 1.0 or prev.isVariant ~= isVariant or prev.nrt ~= nrt then
                  memDirty = true
                end
                state.kiboMem[curMap][wid] = { wid = wid, x = rx, y = ry, z = rz, isVariant = isVariant, nrt = nrt, ts = nowSec, missNear = 0 }
              end
            end
          end
        end
      end
    end
  end)
  state.kiboSeen = newSeen

  -- Merge persistent memory for current map (survives map re-entry when server hasn't pushed distant AOI yet)
  local confirmed = {}
  for wid, k in pairs(liveByWid) do
    confirmed[#confirmed + 1] = k
  end
  if curMap > 0 and state.kiboMem[curMap] then
    local px, py, pz = getPlayerPos()
    local toDel = {}
    for wid, rec in pairs(state.kiboMem[curMap]) do
      if not liveByWid[wid] then
        local dead = (rec.nrt > 0 and nowSec >= rec.nrt) or (rec.nrt == 0 and nowSec - (rec.ts or 0) > 21600)
        if (not dead) and srvData then
          pcall(function()
            local sd = srvData[wid]
            if sd and (sd.complete == true or sd.active == false) then dead = true end
          end)
        end
        if (not dead) and px and pz then
          local d = dist2D(px, pz, rec.x, rec.z)
          if d < 40.0 then
            rec.missNear = (rec.missNear or 0) + 1
            if rec.missNear >= 3 then dead = true end
          else
            rec.missNear = 0
          end
        end
        if dead then
          toDel[#toDel + 1] = wid
        else
          confirmed[#confirmed + 1] = { wid = wid, x = rec.x, y = rec.y, z = rec.z, nativeShown = false, isVariant = rec.isVariant }
        end
      end
    end
    for i = 1, #toDel do
      state.kiboMem[curMap][toDel[i]] = nil
      memDirty = true
    end
  end
  if memDirty then saveKiboMem() end

  table.sort(confirmed, function(a, b) return a.wid < b.wid end)
  local parts = {}
  for i = 1, #confirmed do
    local k = confirmed[i]
    parts[i] = string.format('%d:%.1f:%.1f:%d:%d', k.wid, k.x, k.z, k.nativeShown and 1 or 0, k.isVariant and 1 or 0)
  end
  local sig = tostring(curMap) .. '|' .. table.concat(parts, ';')
  if sig ~= state.lastKiboSig then
    state.lastKiboSig = sig
    state.setSpecialKibos(confirmed, curMap)
    state.lastRouteTick = -10
  end
end

function state.setSpecialKibos(list, mapId)
  local mid = (type(mapId) == 'number' and mapId > 0) and mapId or (state.curMapId or 0)
  local out = {}
  if type(list) == 'table' then
    for i = 1, #list do
      local k = list[i]
      if k and k.wid and k.x and k.z then
        local mx, my = worldToMap(mid, k.x, k.z)
        out[#out + 1] = {
          id = -1000000 - k.wid,
          wid = k.wid,
          x = k.x, y = k.y or 0, z = k.z,
          mx = mx, my = my, map = mid,
          kind = 'kibo',
          cat = 'special_kibo',
          icon = k.isVariant and 'special_kibo' or 'special_kibo_qmark',
          name = '特殊奇波',
          prio = CAT_PRIO.special_kibo,
          isPrio = true,
          nativeShown = k.nativeShown == true,
        }
      end
    end
  end
  state.kiboItems = out
  state.kiboCount = #out
  rebuildFiltered()
end

-- ============================================================
-- 1B. ZERO-AOI FULL-MAP SCANNER (REAL CHESTS + DYNAMIC/FIXED EGGS)
-- ============================================================
local function refreshWorldData(now, curMap)
  if now - state.lastScan < 3.0 then return end
  state.lastScan = now

  local smap = World and World.service and World.service.map
  if not smap then return end
  if curMap > 0 and state.staticCacheMap ~= curMap then
    state.staticCacheMap = curMap
    state.staticCache = {}
  end

  local byId = {}
  local chestCnt, dailyCnt, mimicCnt, dynEggCnt, fixedEggCnt = 0, 0, 0, 0, 0

  -- A. Server Dynamic World Objects: daily real chests + dynamic random eggs (3-day 04:00 cycle)
  pcall(function()
    local mServer = getMemberFast(smap, 'm_Server')
    if not mServer then return end
    local dynObjs = getMemberFast(mServer, 'm_DynamicWorldObj')
    local srvData = getMemberFast(mServer, 'm_ObjectServerDatas')
    if not dynObjs then return end

    for _, v in pairs(dynObjs) do
      if v ~= nil then
        local wid = tonumber(v.worldMapId)
        local sp = tonumber(v.spawnerId)
        local pos = v.pos
        if wid and sp and pos then
          local live = true
          local nrt, lit = 0, 0
          if srvData then
            local okS, sd = pcall(function() return srvData[wid] end)
            if okS and sd ~= nil then
              if sd.active == false or sd.complete == true then
                live = false
              else
                pcall(function() nrt = tonumber(sd.nextRefreshTime) or 0 end)
                pcall(function() lit = tonumber(sd.lastInteractTime) or 0 end)
              end
            end
          end
          if live then
            local mid = tonumber(v.mapId) or curMap
            if mid >= 100000 then mid = math.floor(mid / 1000) end
            if curMap == 0 or mid == curMap then
              if isEggSpawnerId(sp) then
                local info = getEggInfo(sp)
                local cat = 'dyn_egg_normal'
                local isPrio = false
                if info.tier == 'r4' then cat = 'dyn_egg_r4'; isPrio = true
                elseif info.tier == 'rare' then cat = 'dyn_egg_rare'
                elseif info.tier == 'elem' then cat = 'dyn_egg_elem' end
                local mx, my = worldToMap(mid, pos.x or 0, pos.z or 0)
                byId[wid] = {
                  id = wid, x = pos.x or 0, y = pos.y or 0, z = pos.z or 0,
                  mx = mx, my = my, map = mid, spawner = sp,
                  nextRefreshTime = nrt, lastInteractTime = lit,
                  kind = 'dyn_egg', cat = cat, icon = info.icon, name = info.name,
                  prio = CAT_PRIO[cat] or 20, isPrio = isPrio,
                }
              else
                local meta = getSpawnerMeta(sp)
                if meta and REAL_CHEST_OBJTYPES[meta.objType] then
                  local mx, my = worldToMap(mid, pos.x or 0, pos.z or 0)
                  byId[wid] = {
                    id = wid, x = pos.x or 0, y = pos.y or 0, z = pos.z or 0,
                    mx = mx, my = my, map = mid, spawner = sp,
                    kind = 'chest', cat = 'chest_daily', icon = 'chest_daily', name = '日常宝箱',
                    prio = CAT_PRIO.chest_daily, isPrio = false,
                  }
                elseif (meta and meta.objType == 52) or sp == 50022 then
                  local mx, my = worldToMap(mid, pos.x or 0, pos.z or 0)
                  byId[wid] = {
                    id = wid, x = pos.x or 0, y = pos.y or 0, z = pos.z or 0,
                    mx = mx, my = my, map = mid, spawner = sp,
                    kind = 'chest', cat = 'chest_mimic', icon = 'chest_mimic', name = '宝箱怪',
                    prio = CAT_PRIO.chest_mimic, isPrio = false,
                  }
                end
              end
            end
          end
        end
      end
    end
  end)

  -- B. Static Permanent Real Chests & Fixed Static Eggs from m_Local.m_TypeObjects + TDWorldmapTable
  if curMap > 0 then
    pcall(function()
      local mLocal = getMemberFast(smap, 'm_Local')
      local typeObjs = mLocal and getMemberFast(mLocal, 'm_TypeObjects')
      if not typeObjs then return end
      local T = CS.Azur.Gameplay.Table.TDWorldmapTable

      for objTypeKey, idList in pairs(typeObjs) do
        local ks = tostring(objTypeKey)
        local chestCat, chestIcon, chestName = nil, nil, nil
        local isFixedEgg = false

        if ks:find('ChestWooden') or ks:find(': 32$') then
          chestCat, chestIcon, chestName = 'chest_wood', 'chest_wood', '木质宝箱'
        elseif ks:find('ChestIron') or ks:find(': 34$') then
          chestCat, chestIcon, chestName = 'chest_iron', 'chest_iron', '铁质宝箱'
        elseif ks:find('ChestSilver') or ks:find(': 33$') then
          chestCat, chestIcon, chestName = 'chest_iron', 'chest_iron', '银质宝箱'
        elseif ks:find('ChestGold') or ks:find(': 35$') then
          chestCat, chestIcon, chestName = 'chest_gold', 'chest_gold', '金质宝箱'
        elseif ks:find('ChestHoly') or ks:find('ChestDark') or ks:find(': 30$') then
          chestCat, chestIcon, chestName = 'chest_holy', 'chest_holy', '神圣宝箱'
        elseif ks:find('KiboEgg') or ks:find(': 31$') then
          isFixedEgg = true
        end

        if chestCat or isFixedEgg then
          local cnt = 0
          pcall(function() cnt = idList.Count end)
          for i = 0, cnt - 1 do
            local wid = idList[i]
            if wid and not byId[wid] then
              local isA, isC = false, true
              pcall(function() isA = smap:IsObjectActive(wid) end)
              pcall(function() isC = smap:IsObjectComplete(wid) end)
              if isA and not isC then
                local cached = state.staticCache[wid]
                if cached == nil then
                  cached = false
                  local okR, row = pcall(function() return T.GetData(wid, curMap) end)
                  if okR and row ~= nil and tonumber(row.id) == wid then
                    local pos = row.Position
                    local sp = tonumber(row.spawnerId) or 0
                    if pos and (pos.x ~= 0 or pos.z ~= 0) then
                      local mx, my = worldToMap(curMap, pos.x, pos.z)
                      if isFixedEgg then
                        if isEggSpawnerId(sp) then
                          local info = getEggInfo(sp)
                          local isRare = (info.tier == 'r4' or info.tier == 'rare' or info.tier == 'elem')
                          local cat = isRare and 'fixed_egg_rare' or 'fixed_egg_normal'
                          local isPrio = (info.tier == 'r4')
                          cached = {
                            id = wid, x = pos.x, y = pos.y, z = pos.z,
                            mx = mx, my = my, map = curMap, spawner = sp,
                            kind = 'fixed_egg', cat = cat, icon = info.icon, name = info.name,
                            prio = isPrio and CAT_PRIO.dyn_egg_r4 or CAT_PRIO[cat],
                            isPrio = isPrio,
                          }
                        end
                      else
                        local meta = getSpawnerMeta(sp)
                        if not (meta and meta.objType == 52) then
                          cached = {
                            id = wid, x = pos.x, y = pos.y, z = pos.z,
                            mx = mx, my = my, map = curMap, spawner = sp,
                            kind = 'chest', cat = chestCat, icon = chestIcon, name = chestName,
                            prio = CAT_PRIO[chestCat] or 10, isPrio = false,
                          }
                        end
                      end
                    end
                  end
                  state.staticCache[wid] = cached
                end
                if cached then byId[wid] = cached end
              end
            end
          end
        end
      end
    end)
  end

  -- Post-teleport streaming grace: if the egg/target we just teleported for hasn't finished activating yet
  -- (and is NOT completed), keep it for up to 5s after landing so route never bounces to a far-away point.
  if state.pendingTpTargetId and state.pendingTpItem and not byId[state.pendingTpTargetId] then
    local pid = state.pendingTpTargetId
    local item = state.pendingTpItem
    if item.map == curMap and state.postTpGraceUntil and now < state.postTpGraceUntil then
      local isDone = false
      pcall(function()
        local mServer = getMemberFast(smap, 'm_Server')
        local srvData = mServer and getMemberFast(mServer, 'm_ObjectServerDatas')
        local sd = srvData and srvData[pid]
        if sd ~= nil and sd.complete == true then isDone = true end
      end)
      if not isDone then
        pcall(function()
          if smap:IsObjectComplete(pid) == true then isDone = true end
        end)
      end
      if not isDone then
        byId[pid] = item
      else
        state.pendingTpTargetId = nil
        state.pendingTpPos = nil
        state.pendingTpItem = nil
      end
    end
  end

  local list = {}
  for _, it in pairs(byId) do
    if it.kind == 'chest' then
      chestCnt = chestCnt + 1
      if it.cat == 'chest_daily' then dailyCnt = dailyCnt + 1
      elseif it.cat == 'chest_mimic' then mimicCnt = mimicCnt + 1 end
    elseif it.kind == 'dyn_egg' then
      dynEggCnt = dynEggCnt + 1
    else
      fixedEggCnt = fixedEggCnt + 1
    end
    list[#list + 1] = it
  end

  table.sort(list, function(a, b)
    if a.prio ~= b.prio then return a.prio < b.prio end
    return a.id < b.id
  end)

  state.worldItems = list
  state.chestCount = chestCnt
  state.dailyChestCount = dailyCnt
  state.mimicCount = mimicCnt
  state.dynEggCount = dynEggCnt
  state.fixedEggCount = fixedEggCnt
  rebuildFiltered()
end

-- ============================================================
-- 2. 3D HUD OVERLAY (UNIFORM ICON SIZE & OPACITY)
-- ============================================================
local function createSlotObject(parent, name, font)
  local imgType = typeof(UI.Image)
  local tmpType = typeof(TMP.TextMeshProUGUI)
  local txtType = typeof(UI.Text)

  local holder = U.GameObject(name)
  holder.transform:SetParent(parent, false)
  local hrt = holder:AddComponent(typeof(U.RectTransform))
  hrt.anchorMin = U.Vector2(0, 0)
  hrt.anchorMax = U.Vector2(0, 0)
  hrt.pivot = U.Vector2(0.5, 0.5)
  hrt.sizeDelta = U.Vector2(150, 80)

  local iconGo = U.GameObject('Icon')
  iconGo.transform:SetParent(holder.transform, false)
  local iconImg = iconGo:AddComponent(imgType)
  iconImg.raycastTarget = false
  iconImg.sprite = state.sprites.egg_normal
  local irt = iconImg.rectTransform
  irt.anchorMin = U.Vector2(0.5, 0.5)
  irt.anchorMax = U.Vector2(0.5, 0.5)
  irt.anchoredPosition = U.Vector2(0, 8)
  irt.sizeDelta = U.Vector2(BASE_HUD_SIZE, BASE_HUD_SIZE)

  local arrGo = U.GameObject('Arrow')
  arrGo.transform:SetParent(holder.transform, false)
  local arrImg = arrGo:AddComponent(imgType)
  arrImg.raycastTarget = false
  arrImg.sprite = state.sprites.arrow
  local art = arrImg.rectTransform
  art.anchorMin = U.Vector2(0.5, 0.5)
  art.anchorMax = U.Vector2(0.5, 0.5)
  art.anchoredPosition = U.Vector2(0, 8)
  art.sizeDelta = U.Vector2(22, 22)

  local lblGo = U.GameObject('Label')
  lblGo.transform:SetParent(holder.transform, false)
  local lbl, isTmp = nil, false
  do
    local ok, comp = pcall(function() return lblGo:AddComponent(tmpType) end)
    if ok and alive(comp) then
      lbl = comp
      if alive(font) then lbl.font = font end
      lbl.fontSize = 15
      lbl.alignment = TMP.TextAlignmentOptions.Center
      lbl.enableWordWrapping = false
      lbl.raycastTarget = false
      pcall(function() lbl.outlineWidth = 0.28; lbl.outlineColor = U.Color32(10, 12, 18, 240) end)
      isTmp = true
    end
  end
  if not lbl then
    lbl = lblGo:AddComponent(txtType)
    lbl.fontSize = 14
    lbl.alignment = U.TextAnchor.MiddleCenter
    lbl.raycastTarget = false
  end
  local lrt = lbl.rectTransform
  lrt.anchorMin = U.Vector2(0.5, 0.5)
  lrt.anchorMax = U.Vector2(0.5, 0.5)
  lrt.anchoredPosition = U.Vector2(0, -(BASE_HUD_SIZE * 0.5 + 8))
  lrt.sizeDelta = U.Vector2(220, 26)

  holder:SetActive(false)
  return {
    go = holder, rt = hrt,
    icon = iconImg, iconRt = irt,
    arrow = arrImg, arrowGo = arrGo, arrowRt = art,
    label = lbl, lblRt = lrt, isTmp = isTmp,
    lastScale = 0,
  }
end

local function createOverlay()
  if alive(state.root) then return true end
  buildSprites()
  local go = U.GameObject('__AzurLua_MyRadarCanvas')
  U.Object.DontDestroyOnLoad(go)
  local canvas = go:AddComponent(typeof(U.Canvas))
  canvas.renderMode = U.RenderMode.ScreenSpaceOverlay
  canvas.sortingOrder = 2518
  local cg = go:AddComponent(typeof(U.CanvasGroup))
  cg.blocksRaycasts = false
  cg.interactable = false
  cg.alpha = state.hudOpacity
  state.root = go
  state.canvasGroup = cg

  local font = findGameFont()
  for i = 1, MAX_HUD_SLOTS do
    state.slots[i] = createSlotObject(go.transform, 'MySlot_' .. i, font)
  end
  state.bigTracker = createSlotObject(go.transform, 'BigMapEdgeTracker', font)
  return true
end

local function hideBigTracker()
  if state.bigTracker and alive(state.bigTracker.go) and state.bigTracker.go.activeSelf then
    state.bigTracker.go:SetActive(false)
  end
end

local function hideAllSlots()
  for i = 1, MAX_HUD_SLOTS do
    local s = state.slots[i]
    if s and alive(s.go) and s.go.activeSelf then s.go:SetActive(false) end
  end
  state.hudActiveCount = 0
end

-- ============================================================
-- 3. NATIVE BIGMAP & MINIMAP PIN LAYER (UNIFORM SIZE & OPACITY PER MAP)
-- ============================================================
local function isUnderMiniMap(tr)
  local cur = tr
  for _ = 1, 8 do
    if not alive(cur) then break end
    local ln = tostring(cur.name or ''):lower()
    if ln:find('minimap', 1, true) or ln:find('maincity', 1, true) then return true end
    cur = cur.parent
  end
  return false
end

local function attachMapContainer(imgMapRt, kind)
  if not alive(imgMapRt) then return end
  local trueKind = isUnderMiniMap(imgMapRt) and 'minimap' or 'bigmap'
  local key = imgMapRt:GetInstanceID()
  local existing = state.mapContainers[key]
  if existing and alive(existing.go) and alive(existing.imgMapRt) then
    existing.kind = trueKind
    return
  end
  kind = trueKind

  local host = imgMapRt:Find('Layer3/noMaskNode')
  if not alive(host) then host = imgMapRt:Find('Layer3') end
  if not alive(host) then host = imgMapRt end

  local old = host:Find('__AzurLua_WorldRadarBetaMapPins')
  if alive(old) then pcall(function() U.Object.Destroy(old.gameObject) end) end

  local go = U.GameObject('__AzurLua_WorldRadarBetaMapPins')
  go.transform:SetParent(host, false)
  local rt = go:AddComponent(typeof(U.RectTransform))
  rt.anchorMin = U.Vector2(0.5, 0.5)
  rt.anchorMax = U.Vector2(0.5, 0.5)
  rt.pivot = U.Vector2(0.5, 0.5)
  rt.anchoredPosition = U.Vector2(0, 0)
  rt.sizeDelta = U.Vector2(0, 0)
  rt.localScale = U.Vector3(1, 1, 1)
  local cg = go:AddComponent(typeof(U.CanvasGroup))
  cg.blocksRaycasts = false
  cg.interactable = false
  cg.alpha = (kind == 'bigmap') and state.bigMapOpacity or state.miniMapOpacity
  go.transform:SetAsLastSibling()

  local routeGo = U.GameObject('RouteLines')
  routeGo.transform:SetParent(go.transform, false)
  local routeRt = routeGo:AddComponent(typeof(U.RectTransform))
  routeRt.anchorMin = U.Vector2(0.5, 0.5)
  routeRt.anchorMax = U.Vector2(0.5, 0.5)
  routeRt.pivot = U.Vector2(0.5, 0.5)
  routeRt.anchoredPosition = U.Vector2(0, 0)
  routeRt.sizeDelta = U.Vector2(0, 0)
  routeRt.localScale = U.Vector3(1, 1, 1)
  routeGo.transform:SetAsFirstSibling()

  state.mapContainers[key] = {
    key = key, kind = kind, imgMapRt = imgMapRt,
    go = go, rt = rt, cg = cg, pins = {},
    routeGo = routeGo, routeRt = routeRt, lines = {},
  }
end

local function findImgMapUnder(rootGo, kind)
  if not alive(rootGo) then return end
  local rts = rootGo:GetComponentsInChildren(typeof(U.RectTransform), true)
  if not rts or rts.Length == 0 then return end
  for i = 0, rts.Length - 1 do
    local rt = rts[i]
    if alive(rt) and rt.gameObject.name == 'imgMap' then
      local sd = rt.sizeDelta
      if sd.x >= 1024 and sd.y >= 1024 then
        attachMapContainer(rt, kind)
      end
    end
  end
end

local function scanMapContainers(now)
  if now - state.lastMapScan < 1.2 then return end
  state.lastMapScan = now

  local hasMini, hasBig = false, false
  for k, c in pairs(state.mapContainers) do
    if not alive(c.imgMapRt) or not alive(c.go) then
      state.mapContainers[k] = nil
    else
      if c.kind == 'minimap' then hasMini = true
      elseif c.kind == 'bigmap' then hasBig = true end
    end
  end

  if hasMini and hasBig then return end

  if C_UIMgr and C_UIMgr.GetPage then
    if not hasMini then
      local mc = C_UIMgr.GetPage('pageMainCity')
      if mc and alive(mc.gameObject) then findImgMapUnder(mc.gameObject, 'minimap') end
    end
    if not hasBig then
      for _, pname in ipairs({'pageBigMap', 'pageWorldMap', 'pageMap'}) do
        local p = C_UIMgr.GetPage(pname)
        if p and p.bOpen and alive(p.gameObject) then
          findImgMapUnder(p.gameObject, 'bigmap')
          break
        end
      end
    end
  end

  -- Only run expensive scene-wide Canvas scan if minimap container is missing, throttled to 8s
  if not hasMini and (now - (state.lastFallbackMapScan or -100) >= 8.0) then
    state.lastFallbackMapScan = now
    local canvases = U.Object.FindObjectsOfType(typeof(U.Canvas))
    if canvases and canvases.Length > 0 then
      for i = 0, canvases.Length - 1 do
        local cv = canvases[i]
        if alive(cv) and cv.isRootCanvas and cv.gameObject.activeInHierarchy then
          local n = tostring(cv.gameObject.name or ''):lower()
          if n:find('map') or n:find('main') then
            local kind = (n:find('big') or n:find('world')) and 'bigmap' or 'minimap'
            findImgMapUnder(cv.gameObject, kind)
          end
        end
      end
    end
  end
end

local function ensureMapPin(c, idx, isBigMap)
  local pin = c.pins[idx]
  if pin and alive(pin.go) then return pin end

  local holder = U.GameObject('MRPin_' .. idx)
  holder.transform:SetParent(c.rt, false)
  local rt = holder:AddComponent(typeof(U.RectTransform))
  rt.anchorMin = U.Vector2(0.5, 0.5)
  rt.anchorMax = U.Vector2(0.5, 0.5)
  rt.pivot = U.Vector2(0.5, 0.5)
  rt.sizeDelta = U.Vector2(40, 40)

  local img = holder:AddComponent(typeof(UI.Image))
  img.raycastTarget = false
  img.sprite = state.sprites.egg_normal

  local lbl, lrt = nil, nil
  if isBigMap then
    local font = findGameFont()
    local lgo = U.GameObject('Tag')
    lgo.transform:SetParent(holder.transform, false)
    local ok, comp = pcall(function() return lgo:AddComponent(typeof(TMP.TextMeshProUGUI)) end)
    if ok and alive(comp) then
      lbl = comp
      if alive(font) then lbl.font = font end
      lbl.fontSize = 13
      lbl.alignment = TMP.TextAlignmentOptions.Center
      lbl.enableWordWrapping = false
      lbl.raycastTarget = false
      lbl.color = state.colors.dyn_egg_r4
      pcall(function() lbl.outlineWidth = 0.30; lbl.outlineColor = U.Color32(10, 12, 18, 245) end)
      lrt = lbl.rectTransform
      lrt.anchorMin = U.Vector2(0.5, 0.5)
      lrt.anchorMax = U.Vector2(0.5, 0.5)
      lrt.anchoredPosition = U.Vector2(0, -30)
      lrt.sizeDelta = U.Vector2(130, 22)
      lgo:SetActive(false)
    end
  end

  holder:SetActive(false)
  pin = { go = holder, rt = rt, img = img, lbl = lbl, lrt = lrt, lastSp = nil, lastSize = 0, lastTag = nil, lastTagCat = nil }
  c.pins[idx] = pin
  return pin
end

local function getWhiteSprite()
  if alive(state.whiteSprite) then return state.whiteSprite end
  local tex = U.Texture2D(2, 2, U.TextureFormat.RGBA32, false)
  local w = U.Color(1, 1, 1, 1)
  tex:SetPixel(0, 0, w); tex:SetPixel(1, 0, w)
  tex:SetPixel(0, 1, w); tex:SetPixel(1, 1, w)
  tex:Apply()
  state.whiteSprite = U.Sprite.Create(tex, U.Rect(0, 0, 2, 2), U.Vector2(0.5, 0.5), 100)
  return state.whiteSprite
end

local function ensureRouteLine(c, idx)
  local ln = c.lines[idx]
  if ln and alive(ln.go) then return ln end
  local go = U.GameObject('RLine_' .. idx)
  go.transform:SetParent(c.routeRt, false)
  local rt = go:AddComponent(typeof(U.RectTransform))
  rt.anchorMin = U.Vector2(0.5, 0.5)
  rt.anchorMax = U.Vector2(0.5, 0.5)
  rt.pivot = U.Vector2(0.5, 0.5)
  local img = go:AddComponent(typeof(UI.Image))
  img.raycastTarget = false
  img.sprite = getWhiteSprite()
  go:SetActive(false)
  ln = { go = go, rt = rt, img = img }
  c.lines[idx] = ln
  return ln
end

local function syncRouteLines(c, lsc, px, pz)
  if not c.routeRt or not alive(c.routeGo) then return end
  local isBig = (c.kind == 'bigmap')
  local rItems = state.routeItems
  local n = #rItems
  if (not state.routeEnabled) or (not isBig and not state.showMiniMapRoute) or n == 0 then
    for i = 1, #c.lines do
      local ln = c.lines[i]
      if ln and alive(ln.go) and ln.go.activeSelf then ln.go:SetActive(false) end
    end
    return
  end

  local thick = math.max(1.8, math.min(18.0, (isBig and 3.5 or 3.0) / lsc))
  local maxJump = state.routeMaxJump or 450
  local colFirst = U.Color(1.0, 0.88, 0.29, 0.92)
  local colNext = U.Color(0.31, 0.89, 0.93, 0.78)
  local used = 0

  local function drawSeg(ax, ay, bx, by, col, wMult)
    local dx, dy = bx - ax, by - ay
    local len = math.sqrt(dx * dx + dy * dy)
    if len < 2.0 then return end
    used = used + 1
    local ln = ensureRouteLine(c, used)
    ln.rt.localPosition = U.Vector3((ax + bx) * 0.5, (ay + by) * 0.5, 0)
    ln.rt.sizeDelta = U.Vector2(len, thick * (wMult or 1.0))
    ln.rt.localEulerAngles = U.Vector3(0, 0, math.deg((math.atan2 or math.atan)(dy, dx)))
    ln.img.color = col
    if not ln.go.activeSelf then ln.go:SetActive(true) end
  end

  -- First leg: from recommended teleporter (if teleporting) OR from player (if flying direct)
  if state.routeNeedTp and state.routeNextTp and rItems[1].mx and rItems[1].my then
    if isBig or (not px) or dist2D(px, pz, rItems[1].x, rItems[1].z) <= 650 or dist2D(px, pz, state.routeNextTp.x, state.routeNextTp.z) <= 650 then
      drawSeg(state.routeNextTp.mx, state.routeNextTp.my, rItems[1].mx, rItems[1].my, colFirst, 1.35)
    end
  elseif px and pz and state.curMapId > 0 and rItems[1].mx and rItems[1].my then
    if dist2D(px, pz, rItems[1].x, rItems[1].z) <= maxJump then
      local pmx, pmy = worldToMap(state.curMapId, px, pz)
      if pmx and pmy then
        drawSeg(pmx, pmy, rItems[1].mx, rItems[1].my, colFirst, 1.35)
      end
    end
  end

  -- Subsequent legs between consecutive stops
  for i = 1, n - 1 do
    local a, b = rItems[i], rItems[i + 1]
    if a.mx and a.my and b.mx and b.my then
      if dist2D(a.x, a.z, b.x, b.z) <= maxJump then
        if isBig or (not px) or dist2D(px, pz, a.x, a.z) <= 650 or dist2D(px, pz, b.x, b.z) <= 650 then
          drawSeg(a.mx, a.my, b.mx, b.my, (i == 1 and used == 0) and colFirst or colNext, (i == 1 and used == 0) and 1.25 or 1.0)
        end
      end
    end
  end

  for i = used + 1, #c.lines do
    local ln = c.lines[i]
    if ln and alive(ln.go) and ln.go.activeSelf then ln.go:SetActive(false) end
  end
end

local function syncMapPins(now, px, pz)
  scanMapContainers(now)
  buildSprites()

  local items = state.filteredItems
  local count = #items
  local bigMapFocusRec, bigMapFocusPin = nil, nil
  local dataVer = state.dataVersion or 0

  for _, c in pairs(state.mapContainers) do
    if alive(c.go) and alive(c.imgMapRt) then
      local isBig = (c.kind == 'bigmap')
      local enabled = state.visible and (isBig and state.showBigMap or (not isBig and state.showMiniMap)) and (count > 0)
      local activeVis = enabled and c.imgMapRt.gameObject.activeInHierarchy
      if c.go.activeSelf ~= activeVis then c.go:SetActive(activeVis) end

      if activeVis then
        local targetAlpha = isBig and state.bigMapOpacity or state.miniMapOpacity
        if alive(c.cg) and math.abs((c.lastAlpha or -1) - targetAlpha) > 0.005 then
          c.cg.alpha = targetAlpha
          c.lastAlpha = targetAlpha
        end

        local lsc = math.abs(c.imgMapRt.localScale.x)
        if lsc < 0.05 then lsc = 1.0 end
        local pct = isBig and state.bigMapScalePct or state.miniMapScalePct
        local invSc = math.max(0.20, math.min(10.0, (1.0 / lsc) * (pct / 100.0)))
        local rotZ = -c.imgMapRt.eulerAngles.z
        local baseSz = isBig and BASE_BIGMAP_SIZE or BASE_MINIMAP_SIZE
        local rotThresh = isBig and 0.4 or 2.0
        local scChanged = math.abs((c.lastInvSc or -1) - invSc) > 0.015
          or math.abs((c.lastRotZ or -999) - rotZ) > rotThresh
        local dataChanged = (c.lastDataVer ~= dataVer) or (not c.wasActiveVis)
        local miniMoved = (not isBig) and px and pz and ((not c.lastCullPx) or dist2D(px, pz, c.lastCullPx, c.lastCullPz) > 18.0)

        if dataChanged or scChanged or miniMoved then
          c.lastInvSc = invSc
          c.lastRotZ = rotZ
          c.lastDataVer = dataVer
          c.wasActiveVis = true
          if not isBig and px and pz then c.lastCullPx = px; c.lastCullPz = pz end
          syncRouteLines(c, lsc, px, pz)
          local nextId = state.routeEnabled and state.routeNextId or nil
          c.routePin = nil
          local shownIdx = 0
          for i = 1, count do
            local it = items[i]
            if it.mx and it.my and (isBig or (not px) or dist2D(px, pz, it.x, it.z) <= 280.0) then
              shownIdx = shownIdx + 1
              local pin = ensureMapPin(c, shownIdx, isBig)
              if pin.lastMx ~= it.mx or pin.lastMy ~= it.my then
                pin.rt.localPosition = U.Vector3(it.mx, it.my, 0)
                pin.lastMx = it.mx; pin.lastMy = it.my
              end
              if math.abs((pin.lastPinSc or -1) - invSc) > 0.008 then
                pin.rt.localScale = U.Vector3(invSc, invSc, 1)
                pin.lastPinSc = invSc
              end
              if math.abs((pin.lastPinRot or -999) - rotZ) > rotThresh * 0.5 then
                pin.rt.localEulerAngles = U.Vector3(0, 0, rotZ)
                pin.lastPinRot = rotZ
              end
              if nextId ~= nil and it.id == nextId then c.routePin = pin end

              if pin.lastSize ~= baseSz then
                pin.rt.sizeDelta = U.Vector2(baseSz, baseSz)
                if pin.lrt then
                  pin.lrt.anchoredPosition = U.Vector2(0, -(baseSz * 0.5 + 10))
                end
                pin.lastSize = baseSz
              end

              local sp = getSprite(it.icon)
              if pin.lastSp ~= sp then
                pin.img.sprite = sp
                pin.img.color = state.colors.white
                pin.lastSp = sp
              end

              if pin.lbl and alive(pin.lbl.gameObject) then
                if not alive(pin.lbl.font) then
                  local f = findGameFont()
                  if alive(f) then pin.lbl.font = f end
                end
                local isNext = (nextId ~= nil and it.id == nextId)
                if isBig and state.bigMapLabels and (it.isPrio or isNext) then
                  local tag
                  if it.cat == 'special_kibo' then tag = '★' .. (it.name or '特殊奇波')
                  elseif isNext then tag = '▶下一站'
                  else tag = '★' .. it.name end
                  if pin.lastTag ~= tag then
                    pin.lbl.text = tag
                    pin.lastTag = tag
                  end
                  local tagCat = isNext and '__next' or it.cat
                  if pin.lastTagCat ~= tagCat then
                    pin.lbl.color = isNext and U.Color(1.0, 0.90, 0.30, 1.0) or (state.colors[it.cat] or state.colors.dyn_egg_r4)
                    pin.lastTagCat = tagCat
                  end
                  if not pin.lbl.gameObject.activeSelf then pin.lbl.gameObject:SetActive(true) end
                elseif pin.lbl.gameObject.activeSelf then
                  pin.lbl.gameObject:SetActive(false)
                end
              end

              if not pin.go.activeSelf then pin.go:SetActive(true) end
            end
          end
          for i = shownIdx + 1, #c.pins do
            local pin = c.pins[i]
            if pin and alive(pin.go) and pin.go.activeSelf then
              pin.go:SetActive(false)
            end
          end

          -- NextTeleportPin on BigMap when next stop recommends teleporting
          if isBig and state.routeEnabled and state.routeNeedTp and state.routeNextTp then
            local tp = state.routeNextTp
            local tpPin = c.tpPin
            if not tpPin or not alive(tpPin.go) then
              tpPin = ensureMapPin(c, 9999, true)
              c.pins[9999] = nil
              c.tpPin = tpPin
            end
            tpPin.rt.localPosition = U.Vector3(tp.mx, tp.my, 0)
            tpPin.rt.localScale = U.Vector3(invSc * 1.15, invSc * 1.15, 1)
            tpPin.rt.localEulerAngles = U.Vector3(0, 0, rotZ)
            if tpPin.lastSize ~= baseSz then
              tpPin.rt.sizeDelta = U.Vector2(baseSz, baseSz)
              if tpPin.lrt then tpPin.lrt.anchoredPosition = U.Vector2(0, -(baseSz * 0.5 + 10)) end
              tpPin.lastSize = baseSz
            end
            if tpPin.lastSp ~= state.sprites.teleport_next then
              tpPin.img.sprite = state.sprites.teleport_next
              tpPin.img.color = state.colors.white
              tpPin.lastSp = state.sprites.teleport_next
            end
            if tpPin.lbl and alive(tpPin.lbl.gameObject) then
              if not alive(tpPin.lbl.font) then
                local f = findGameFont()
                if alive(f) then tpPin.lbl.font = f end
              end
              local tag = '传·' .. tp.name
              if tpPin.lastTag ~= tag then tpPin.lbl.text = tag; tpPin.lastTag = tag end
              if tpPin.lastTagCat ~= '__tp' then
                tpPin.lbl.color = U.Color(0.35, 0.94, 1.0, 1.0)
                tpPin.lastTagCat = '__tp'
              end
              if not tpPin.lbl.gameObject.activeSelf then tpPin.lbl.gameObject:SetActive(true) end
            end
            tpPin.go.transform:SetAsLastSibling()
            if not tpPin.go.activeSelf then tpPin.go:SetActive(true) end
          elseif c.tpPin and alive(c.tpPin.go) and c.tpPin.go.activeSelf then
            c.tpPin.go:SetActive(false)
          end
        end

        if isBig then
          bigMapFocusRec = c
          if state.routeEnabled and state.routeNeedTp and c.tpPin and alive(c.tpPin.go) and c.tpPin.go.activeSelf then
            bigMapFocusPin = c.tpPin
          elseif state.routeEnabled and c.routePin and alive(c.routePin.go) and c.routePin.go.activeSelf then
            bigMapFocusPin = c.routePin
          end
        end
      else
        c.wasActiveVis = false
      end
    end
  end
  return bigMapFocusRec, bigMapFocusPin
end

-- BigMap Off-Screen Quest-Style Edge Directional Indicator (learned from chest.radar)
local function updateBigMapTracker(bigRec, focusPin, sw, sh, effScale)
  if not state.visible or not state.showBigMap or not state.routeEnabled or not bigRec or not focusPin or not alive(focusPin.rt) then
    hideBigTracker()
    return
  end
  if not createOverlay() or not state.bigTracker then return end

  local mapCam = nil
  local okCanvas, cv = pcall(function() return bigRec.imgMapRt:GetComponentInParent(typeof(U.Canvas)) end)
  if okCanvas and alive(cv) and cv.renderMode ~= U.RenderMode.ScreenSpaceOverlay then
    mapCam = cv.worldCamera
  end

  local sp = U.RectTransformUtility.WorldToScreenPoint(mapCam, focusPin.rt.position)
  local padX = math.min(sw * 0.28, math.max(76 * effScale, sw * 0.06))
  local padY = math.min(sh * 0.28, math.max(76 * effScale, sh * 0.08))
  local onScreen = sp.x >= padX and sp.x <= sw - padX and sp.y >= padY and sp.y <= sh - padY
  if onScreen then
    hideBigTracker()
    return
  end

  local cx, cy = sw * 0.5, sh * 0.5
  local rx, ry = math.max(80, cx - padX), math.max(80, cy - padY)
  local vx, vy = sp.x - cx, sp.y - cy
  if math.abs(vx) < 1e-3 and math.abs(vy) < 1e-3 then vy = 1 end
  local norm = math.sqrt((vx / rx) ^ 2 + (vy / ry) ^ 2)
  local sx = cx + (norm > 1e-4 and vx / norm or 0)
  local sy = cy + (norm > 1e-4 and vy / norm or 0)
  local angleDeg = math.deg((math.atan2 or math.atan)(vy, vx))

  local bt = state.bigTracker
  bt.rt.anchoredPosition = U.Vector2(sx, sy)
  bt.rt.localScale = U.Vector3(effScale * 1.12, effScale * 1.12, 1)

  local col, txt, ico
  if state.routeNeedTp and state.routeNextTp then
    ico = state.sprites.teleport_next
    col = U.Color(0.35, 0.94, 1.0, 1.0)
    txt = '传·' .. state.routeNextTp.name
  else
    local first = state.routeItems[1]
    ico = first and getSprite(first.icon) or state.sprites.chest_daily
    col = U.Color(1.0, 0.90, 0.30, 1.0)
    txt = first and ('▶' .. first.name) or '▶下一站'
  end

  if bt.lastSp ~= ico then bt.icon.sprite = ico; bt.icon.color = state.colors.white; bt.lastSp = ico end
  if bt.lastText ~= txt then bt.label.text = txt; bt.lastText = txt end
  bt.label.color = col

  local arrowDist = math.floor(BASE_HUD_SIZE * 0.5 + 12)
  local rad = math.rad(angleDeg)
  bt.arrowGo:SetActive(true)
  bt.arrowRt.anchoredPosition = U.Vector2(math.cos(rad) * arrowDist, 8 + math.sin(rad) * arrowDist)
  bt.arrowRt.localEulerAngles = U.Vector3(0, 0, angleDeg)
  bt.arrow.color = col
  if not bt.go.activeSelf then bt.go:SetActive(true) end
end

-- ============================================================
-- 4. PER-FRAME UPDATE
-- ============================================================
local function getPlayerPos(cam)
  local ok, pos = pcall(function()
    local unit = World.playerMgr.myPlayerUnit
    if unit and alive(unit.gameObject) then
      return unit.gameObject.transform.position
    end
    return nil
  end)
  if ok and pos then return pos.x, pos.y, pos.z end
  if alive(cam) then
    local p = cam.transform.position
    return p.x, p.y, p.z
  end
  return nil
end

local function getPageNameSafe(p)
  if p == nil then return '' end
  if type(p) == 'string' then return p end
  local ok, nm = pcall(function()
    if p.pageName and tostring(p.pageName) ~= '' then return tostring(p.pageName) end
    if p.gameObject and alive(p.gameObject) then return tostring(p.gameObject.name or '') end
    if p.name and tostring(p.name) ~= '' then return tostring(p.name) end
    return ''
  end)
  return (ok and nm) or ''
end

local function isGoVisuallyShown(go)
  if not alive(go) or not go.activeInHierarchy then return false end
  local id = go:GetInstanceID()
  local entry = state.visCompCache[id]
  if not entry or not alive(entry.go) then
    local cvs, cgs = {}, {}
    local cur = go.transform
    for _ = 1, 6 do
      if not alive(cur) then break end
      local okC, cv = pcall(function() return cur:GetComponent(typeof(U.Canvas)) end)
      if okC and alive(cv) then cvs[#cvs + 1] = cv end
      local okG, cg = pcall(function() return cur:GetComponent(typeof(U.CanvasGroup)) end)
      if okG and alive(cg) then cgs[#cgs + 1] = cg end
      cur = cur.parent
    end
    entry = { go = go, cvs = cvs, cgs = cgs }
    state.visCompCache[id] = entry
  end
  for i = 1, #entry.cvs do
    local cv = entry.cvs[i]
    if alive(cv) and cv.enabled == false then return false end
  end
  for i = 1, #entry.cgs do
    local cg = entry.cgs[i]
    if alive(cg) and cg.alpha <= 0.05 then return false end
  end
  return true
end

local function isWorldAllowedPage(nm)
  if not nm or nm == '' then return true end
  local ln = nm:lower()
  if ln:find('maincity', 1, true) then return true end
  if ln:find('toast', 1, true) or ln:find('tips', 1, true) or ln:find('float', 1, true)
     or ln:find('notice', 1, true) or ln:find('reward', 1, true) or ln:find('drop', 1, true)
     or ln:find('interact', 1, true) or ln:find('hud', 1, true) or ln:find('watermark', 1, true)
     or ln:find('joystick', 1, true) or ln:find('battle', 1, true) or ln:find('mask', 1, true)
     or ln:find('marquee', 1, true) or ln:find('uid', 1, true) then
    return true
  end
  return false
end

local function isInGameplay(now)
  if state.lastUiCheck and (now - state.lastUiCheck) < 0.25 then
    return state.cachedInGameplay ~= false
  end
  state.lastUiCheck = now

  -- Hide 3D HUD outside open-world maps (e.g. Homeland / dungeons)
  if state.curMapId and state.curMapId > 0 and not MAP_TRANSFORMS[state.curMapId] then
    state.cachedInGameplay = false
    state.uiDebug = 'non_world_map:' .. tostring(state.curMapId)
    return false
  end

  local mgr = rawget(_G, 'C_UIMgr')
  if type(mgr) ~= 'table' or type(mgr.GetPage) ~= 'function' then
    state.cachedInGameplay = true
    state.uiDebug = 'no_uimgr'
    return true
  end

  -- 1. pageMainCity must be open, active, and visually shown (Canvas enabled & CanvasGroup alpha > 0.05)
  local mc = mgr.GetPage('pageMainCity')
  if not mc or not mc.bOpen or not isGoVisuallyShown(mc.gameObject) then
    state.cachedInGameplay = false
    state.uiDebug = 'maincity_hidden'
    return false
  end

  -- 2. If we have a bound minimap container under pageMainCity, it must also be visually shown
  for _, c in pairs(state.mapContainers) do
    if c.kind == 'minimap' and alive(c.imgMapRt) then
      if not isGoVisuallyShown(c.imgMapRt.gameObject) then
        state.cachedInGameplay = false
        state.uiDebug = 'minimap_hidden'
        return false
      end
    end
  end

  -- 3. Check explicit map pages
  for _, pname in ipairs({'pageBigMap', 'pageWorldMap', 'pageMap'}) do
    local p = mgr.GetPage(pname)
    if p ~= nil and p.bOpen and isGoVisuallyShown(p.gameObject) then
      state.cachedInGameplay = false
      state.uiDebug = 'map_open:' .. pname
      return false
    end
  end

  -- 4. Check top showed page across default & all EUIGroup layers (handles string / table / userdata)
  if type(mgr.GetShowedTopPage) == 'function' then
    local dbgParts = {}
    local blockedReason = nil
    local function inspectTop(label, top)
      if top == nil then return end
      local tn = getPageNameSafe(top)
      local pg = (type(top) == 'string') and mgr.GetPage(top) or top
      local vis = true
      if pg ~= nil then
        local okVis, v = pcall(function() return isGoVisuallyShown(pg.gameObject) end)
        if okVis then vis = v end
      end
      dbgParts[#dbgParts + 1] = label .. '=' .. tn .. '(vis=' .. tostring(vis) .. ')'
      if not blockedReason and tn ~= '' and vis and not isWorldAllowedPage(tn) then
        -- Check EUIGroup.Stack (main page stack: ESC/Character/Kibo/Bag/Homeland/BigMap/Settings) and ignore Freedom (pageFps)
        local ll = label:lower()
        if ll == 'default' or ll:find('stack', 1, true) then
          blockedReason = label .. ':' .. tn
        end
      end
    end

    local okTop, top = pcall(mgr.GetShowedTopPage)
    if okTop then inspectTop('default', top) end
    if not state.stackGroupResolved then
      state.stackGroupResolved = true
      local okG, sg = pcall(function()
        local vals = CS.System.Enum.GetValues(typeof(CS.Azur.Gameplay.EUIGroup))
        for i = 0, vals.Length - 1 do
          local v = vals:GetValue(i)
          if tostring(v):lower():find('stack', 1, true) then return v end
        end
        return nil
      end)
      state.stackGroup = okG and sg or nil
    end
    if state.stackGroup ~= nil then
      local okG, tg = pcall(mgr.GetShowedTopPage, state.stackGroup)
      if okG then inspectTop('Stack', tg) end
    end
    state.uiDebug = (blockedReason and ('BLOCK:' .. blockedReason .. ' | ') or 'OK | ') .. table.concat(dbgParts, '; ')
    if blockedReason then
      state.cachedInGameplay = false
      return false
    end
  end

  state.cachedInGameplay = true
  return true
end

local function updateRadar()
  local now = U.Time.realtimeSinceStartupAsDouble
  if not state.lastMapIdTick or (now - state.lastMapIdTick >= 1.0) then
    state.lastMapIdTick = now
    state.curMapId = getCurrentMapId() or 0
  end
  local curMap = state.curMapId or 0
  refreshSpecialKibos(now, curMap)
  refreshWorldData(now, curMap)

  if not alive(state.mainCam) or not state.lastCamTick or (now - state.lastCamTick >= 1.0) then
    state.lastCamTick = now
    state.mainCam = U.Camera.main
  end
  local cam = state.mainCam
  if alive(cam) and (not state.lastPosTick or (now - state.lastPosTick >= 0.25)) then
    state.lastPosTick = now
    state.px, state.py, state.pz = getPlayerPos(cam)
  end
  local px, py, pz = state.px, state.py, state.pz

  local movedDist = (px and state.lastRoutePx) and dist2D(px, pz, state.lastRoutePx, state.lastRoutePz) or 9999
  local jumped = (px ~= nil and state.lastRoutePx ~= nil and movedDist > 120.0)
  if jumped then
    state.lastMapIdTick = now
    state.curMapId = getCurrentMapId() or 0
    curMap = state.curMapId or 0
    state.postTpGraceUntil = now + 5.0
    state.postTpSettleAt = now + 1.5
    state.lastScan = -10
    refreshWorldData(now, curMap)
  elseif state.postTpSettleAt and now >= state.postTpSettleAt then
    state.postTpSettleAt = nil
    state.lastScan = -10
    refreshWorldData(now, curMap)
    state.lastRouteTick = -10
  end

  local needRoute = (state.lastRouteTick < 0)
    or jumped
    or (now - state.lastRouteTick >= 3.0 and px and movedDist > 30.0)
  if needRoute then
    state.lastRouteTick = now
    state.lastRoutePx = px
    state.lastRoutePz = pz
    pcall(rebuildRoute, px, pz)
  end

  local okM, bigRec, focusPin = pcall(syncMapPins, now, px, pz)
  local sw, sh = U.Screen.width, U.Screen.height
  local resScale = math.max(0.6, math.min(2.5, (sh > 100 and sh or 1080) / 1080.0))
  local effHudScale = resScale * (state.hudScalePct / 100.0)

  if okM and bigRec and sw >= 100 and sh >= 100 then
    hideAllSlots()
    pcall(updateBigMapTracker, bigRec, focusPin, sw, sh, effHudScale)
    return
  end
  hideBigTracker()

  if not state.visible or not state.showHud or not isInGameplay(now) or not alive(cam) or not px then
    hideAllSlots()
    return
  end

  if now - state.lastLogicTick >= 0.25 then
    state.lastLogicTick = now
    local prioCands, normCands = {}, {}
    local nextId = state.routeEnabled and state.routeNextId or nil
    local nativeKiboRange = state.nativeKiboOuterDist or 43.0
    for _, it in ipairs(state.filteredItems) do
      local dx, dy, dz = it.x - px, it.y - py, it.z - pz
      local dist = math.sqrt(dx * dx + dy * dy + dz * dz)
      local isNext = (nextId ~= nil and it.id == nextId)
      local hideInNative = (it.cat == 'special_kibo') and (it.nativeShown or dist <= nativeKiboRange)
      if (not hideInNative) and (dist <= state.hudMaxRange or isNext or (it.cat == 'special_kibo' and state.alwaysShowPriority)) then
        local row = { it = it, dist = dist, dh = dy, isNext = isNext }
        if isNext or (it.isPrio and state.alwaysShowPriority) then
          prioCands[#prioCands + 1] = row
        else
          normCands[#normCands + 1] = row
        end
      end
    end
    table.sort(prioCands, function(a, b)
      if a.isNext ~= b.isNext then return a.isNext end
      if a.it.prio ~= b.it.prio then return a.it.prio > b.it.prio end
      return a.dist < b.dist
    end)
    table.sort(normCands, function(a, b) return a.dist < b.dist end)

    local picked = {}
    if state.routeEnabled and state.routeNeedTp and state.routeNextTp then
      local tp = state.routeNextTp
      local tdx, tdy, tdz = tp.x - px, (tp.y or py) - py, tp.z - pz
      local tdist = math.sqrt(tdx * tdx + tdy * tdy + tdz * tdz)
      picked[1] = {
        it = { id = -999999, x = tp.x, y = tp.y or py, z = tp.z, icon = 'teleport_next', cat = '__tp', kind = 'tp', name = '传·' .. tp.name, prio = 999 },
        dist = tdist, dh = tdy, isNext = false, isTp = true,
      }
    end
    for _, r in ipairs(prioCands) do
      if #picked >= MAX_HUD_SLOTS then break end
      picked[#picked + 1] = r
    end
    local limit = math.min(MAX_HUD_SLOTS, math.max(1, state.hudNearest))
    for _, r in ipairs(normCands) do
      if #picked >= limit then break end
      picked[#picked + 1] = r
    end
    state.cachedHud = picked
  end

  local sw, sh = U.Screen.width, U.Screen.height
  if sw < 100 or sh < 100 then
    hideAllSlots()
    return
  end
  if not createOverlay() then return end

  if alive(state.canvasGroup) and math.abs((state.lastHudAlpha or -1) - state.hudOpacity) > 0.005 then
    state.canvasGroup.alpha = state.hudOpacity
    state.lastHudAlpha = state.hudOpacity
  end
  if not alive(state.font) then
    local f = findGameFont()
    if f then
      for i = 1, MAX_HUD_SLOTS do
        local s = state.slots[i]
        if s and s.isTmp and alive(s.label) then s.label.font = f end
      end
      if state.bigTracker and state.bigTracker.isTmp and alive(state.bigTracker.label) then
        state.bigTracker.label.font = f
      end
    end
  end

  local resScale = math.max(0.6, math.min(2.5, sh / 1080.0))
  local effHudScale = resScale * (state.hudScalePct / 100.0)
  local cx, cy = sw * 0.5, sh * 0.5
  local padX = math.min(sw * 0.32, math.max(54 * effHudScale, sw * 0.045))
  local padY = math.min(sh * 0.32, math.max(54 * effHudScale, sh * 0.055))
  local rx, ry = math.max(60, cx - padX), math.max(60, cy - padY)

  local cols = state.colors
  local arrowDist = math.floor(BASE_HUD_SIZE * 0.5 + 10)
  if not state.nextCol then state.nextCol = U.Color(1.0, 0.90, 0.30, 1.0) end
  if not state.tpCol then state.tpCol = U.Color(0.35, 0.94, 1.0, 1.0) end
  local nextCol = state.nextCol
  local tpCol = state.tpCol
  local shown = 0

  for i = 1, MAX_HUD_SLOTS do
    local s = state.slots[i]
    local row = state.cachedHud[i]
    if row and s and alive(s.go) then
      shown = shown + 1
      local it = row.it
      local sp = cam:WorldToScreenPoint(U.Vector3(it.x, it.y + 1.4, it.z))
      local behind = sp.z < 0
      local sx, sy = sp.x, sp.y
      if behind then sx = sw - sx; sy = sh - sy end
      local onScreen = (not behind) and sx >= padX and sx <= sw - padX and sy >= padY and sy <= sh - padY
      local angleDeg = 0
      if not onScreen then
        local vx, vy = sx - cx, sy - cy
        if math.abs(vx) < 1e-3 and math.abs(vy) < 1e-3 then vy = -1 end
        local norm = math.sqrt((vx / rx) * (vx / rx) + (vy / ry) * (vy / ry))
        if norm > 1e-4 then sx = cx + vx / norm; sy = cy + vy / norm end
        angleDeg = math.deg((math.atan2 or math.atan)(vy, vx))
      end

      if math.abs((s.lastSx or -9999) - sx) >= 0.5 or math.abs((s.lastSy or -9999) - sy) >= 0.5 then
        s.rt.anchoredPosition = U.Vector2(sx, sy)
        s.lastSx = sx; s.lastSy = sy
      end
      if math.abs((s.lastScale or 0) - effHudScale) > 0.005 then
        s.rt.localScale = U.Vector3(effHudScale, effHudScale, 1)
        s.lastScale = effHudScale
      end

      local targetSp = getSprite(it.icon)
      if s.lastSp ~= targetSp then
        s.icon.sprite = targetSp
        s.icon.color = cols.white
        s.lastSp = targetSp
      end

      local colKey = row.isTp and '__tp' or (row.isNext and '__next' or it.cat)
      local col = row.isTp and tpCol or (row.isNext and nextCol or (cols[it.cat] or cols.dyn_egg_normal))
      if not onScreen then
        if not s.lastArrowOn then s.arrowGo:SetActive(true); s.lastArrowOn = true end
        if math.abs((s.lastArrowDeg or -9999) - angleDeg) >= 0.5 then
          local rad = math.rad(angleDeg)
          s.arrowRt.anchoredPosition = U.Vector2(math.cos(rad) * arrowDist, 8 + math.sin(rad) * arrowDist)
          s.arrowRt.localEulerAngles = U.Vector3(0, 0, angleDeg)
          s.lastArrowDeg = angleDeg
        end
        if s.lastArrowCol ~= colKey then s.arrow.color = col; s.lastArrowCol = colKey end
      elseif s.lastArrowOn ~= false then
        s.arrowGo:SetActive(false)
        s.lastArrowOn = false
      end

      local distStr = string.format('%dm', math.floor(row.dist + 0.5))
      local elevStr = ''
      if row.dh >= 6 then elevStr = string.format(' ▲%d', math.floor(row.dh + 0.5))
      elseif row.dh <= -6 then elevStr = string.format(' ▼%d', math.floor(-row.dh + 0.5)) end

      local prefix = ''
      if row.isTp then prefix = '★'
      elseif row.isNext then prefix = '▶'
      elseif it.cat == 'special_kibo' then prefix = '★'
      elseif it.isPrio or it.cat == 'chest_holy' then prefix = '★'
      elseif it.cat == 'dyn_egg_rare' or it.cat == 'chest_daily' or it.cat == 'chest_mimic' or it.cat == 'fixed_egg_rare' then prefix = '◆' end
      local txtStr
      if row.isTp then
        txtStr = '★' .. it.name .. ' ' .. distStr
      elseif row.isNext and state.routeNeedTp and state.routeNextTp then
        txtStr = '▶[传·' .. state.routeNextTp.name .. '] ' .. it.name .. ' ' .. distStr .. elevStr
      elseif state.hudChestCompact and it.kind == 'chest' and not row.isNext then
        txtStr = prefix .. distStr .. elevStr
      else
        txtStr = prefix .. it.name .. ' ' .. distStr .. elevStr
      end

      if s.lastText ~= txtStr then s.label.text = txtStr; s.lastText = txtStr end
      if s.lastLblCol ~= colKey then s.label.color = col; s.lastLblCol = colKey end
      if not s.go.activeSelf then s.go:SetActive(true) end
    elseif s and alive(s.go) and s.go.activeSelf then
      s.go:SetActive(false)
    end
  end
  state.hudActiveCount = shown
end

local function onPreRender()
  if state.disposed or state.error then return end
  local t0 = U.Time.realtimeSinceStartupAsDouble
  local ok, err = pcall(updateRadar)
  local dtMs = (U.Time.realtimeSinceStartupAsDouble - t0) * 1000.0
  state.avgMs = (state.avgMs or dtMs) * 0.90 + dtMs * 0.10
  if not ok then
    state.error = tostring(err)
    pcall(hideAllSlots)
  end
end

function state.configure(cfg)
  state.visible            = cfg.visible ~= false
  state.showSpecialKibo    = cfg.showSpecialKibo ~= false
  state.alwaysShowPriority = cfg.alwaysShowPriority ~= false
  state.showChestDaily     = cfg.showChestDaily ~= false
  state.showChestMimic     = cfg.showChestMimic ~= false
  state.showChestHoly      = cfg.showChestHoly ~= false
  state.showChestGold      = cfg.showChestGold ~= false
  state.showChestIron      = cfg.showChestIron ~= false
  state.showChestWood      = cfg.showChestWood ~= false
  state.showDynEggR4       = cfg.showDynEggR4 ~= false
  state.showDynEggRare     = cfg.showDynEggRare ~= false
  state.showDynEggElem     = cfg.showDynEggElem ~= false
  state.showElemHuo        = cfg.showElemHuo ~= false
  state.showElemShui       = cfg.showElemShui ~= false
  state.showElemBing       = cfg.showElemBing ~= false
  state.showElemFeng       = cfg.showElemFeng ~= false
  state.showElemMu         = cfg.showElemMu ~= false
  state.showElemDi         = cfg.showElemDi ~= false
  state.showElemLei        = cfg.showElemLei ~= false
  state.showElemGuang      = cfg.showElemGuang ~= false
  state.showElemAn         = cfg.showElemAn ~= false
  state.showDynEggNormal   = cfg.showDynEggNormal == true
  state.showFixedEggRare   = cfg.showFixedEggRare ~= false
  state.showFixedEggNormal = cfg.showFixedEggNormal == true
  state.routeEnabled       = cfg.routeEnabled ~= false
  state.routeIncludeDaily  = cfg.routeIncludeDaily ~= false
  state.routeIncludeEggs   = cfg.routeIncludeEggs ~= false
  state.routeIncludePerm   = cfg.routeIncludePerm == true
  state.routeMaxJump       = math.max(100, math.min(2000, tonumber(cfg.routeMaxJump) or 450))
  state.showBigMap         = cfg.showBigMap ~= false
  state.bigMapScalePct     = math.max(50, math.min(250, tonumber(cfg.bigMapScalePct) or 100))
  state.bigMapOpacity      = math.max(0.15, math.min(1.0, tonumber(cfg.bigMapOpacity) or 0.95))
  state.bigMapLabels       = cfg.bigMapLabels ~= false
  state.showMiniMap        = cfg.showMiniMap ~= false
  state.showMiniMapRoute   = cfg.showMiniMapRoute ~= false
  state.miniMapScalePct    = math.max(50, math.min(250, tonumber(cfg.miniMapScalePct) or 100))
  state.miniMapOpacity     = math.max(0.15, math.min(1.0, tonumber(cfg.miniMapOpacity) or 0.90))
  state.showHud            = cfg.showHud ~= false
  state.hudScalePct        = math.max(50, math.min(250, tonumber(cfg.hudScalePct) or 100))
  state.hudOpacity         = math.max(0.15, math.min(1.0, tonumber(cfg.hudOpacity) or 0.90))
  state.hudNearest         = math.max(1, math.min(MAX_HUD_SLOTS, tonumber(cfg.hudNearest) or 8))
  state.hudMaxRange        = math.max(100, tonumber(cfg.hudMaxRange) or 2000)
  state.hudChestCompact    = cfg.hudChestCompact == true
  rebuildFiltered(true)
end

function state.dispose()
  state.disposed = true
  if state.attached then
    pcall(function() U.Canvas.preWillRenderCanvases('-', onPreRender) end)
    state.attached = false
  end
  if alive(state.root) then pcall(function() U.Object.Destroy(state.root) end) end
  for _, c in pairs(state.mapContainers) do
    if c and alive(c.go) then pcall(function() U.Object.Destroy(c.go) end) end
  end
  state.root = nil
  state.slots = {}
  state.mapContainers = {}
end

U.Canvas.preWillRenderCanvases('+', onPreRender)
state.attached = true
rawset(_G, '__AZURLUA_WORLD_RADAR_BETA', state)
]==]
