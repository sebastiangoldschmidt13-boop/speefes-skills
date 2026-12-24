playsound minecraft:entity.panda.sneeze player @a ~ ~ ~ 1.5 0.7
playsound minecraft:entity.wind_charge.wind_burst player @a ~ ~ ~ 1.5 0.7
execute anchored eyes run particle minecraft:sneeze ^ ^-0.1 ^1.5 0.6 0.6 0.6 0.1 120
execute anchored eyes run particle minecraft:gust_emitter_small ^ ^-0.3 ^3
effect give @s minecraft:resistance 3 4 true
execute positioned ^ ^1 ^6 run summon minecraft:tnt ~ ~ ~ {fuse:0s,explosion_power:5.0f}
execute positioned ^ ^ ^6 as @e[distance=..8,tag=!sz.me,type=!minecraft:marker,type=!minecraft:tnt] run function hold_it_in:push {along:"0.0030",up:"1.0"}
