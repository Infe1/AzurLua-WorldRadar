local api={}
local modifiers={[0x10]=true,[0x11]=true,[0x12]=true,[0x5b]=true,[0x5c]=true,[0xa0]=true,[0xa1]=true,[0xa2]=true,[0xa3]=true,[0xa4]=true,[0xa5]=true}
function api.binding(setting)
 local key=setting('hotkey_vk',0x76)
 local ctrl,alt,shift=setting('hotkey_ctrl',false),setting('hotkey_alt',false),setting('hotkey_shift',false)
 if math.type(key)~='integer' or key<8 or key>254 or modifiers[key] or key==0x1b or (key==0x73 and alt) or (key==0x2e and ctrl and alt) then key=0x76;ctrl=false;alt=false;shift=false end
 local name=key>=0x70 and key<=0x87 and 'F'..(key-0x6f) or key>=0x30 and key<=0x39 and string.char(key) or key>=0x41 and key<=0x5a and string.char(key) or ({[0x20]='Space',[0x09]='Tab',[0x24]='Home',[0x23]='End',[0x2d]='Insert',[0x2e]='Delete'})[key] or string.format('VK %02X',key)
 return {key=key,ctrl=ctrl,alt=alt,shift=shift,label=(ctrl and 'Ctrl + ' or '')..(alt and 'Alt + ' or '')..(shift and 'Shift + ' or '')..name,signature=key..':'..tostring(ctrl)..':'..tostring(alt)..':'..tostring(shift)}
end
function api.new()
 local signature,held,wasFocused
 return function(setting,down,focused,typing)
  local b=api.binding(setting);local keyDown=down(b.key)
  if b.signature~=signature or not focused or not wasFocused then signature=b.signature;held=keyDown;wasFocused=focused;return false,b.label end
  local pressed=keyDown and not held;held=keyDown
  if not pressed or not focused or typing() then return false,b.label end
  return down(0x11)==b.ctrl and down(0x12)==b.alt and down(0x10)==b.shift,b.label
 end
end
return api
