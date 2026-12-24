playsound minecraft:entity.panda.sneeze player @a ~ ~ ~ 1 1
execute anchored eyes run particle minecraft:sneeze ^ ^-0.1 ^1 0.3 0.3 0.3 0.05 40
execute anchored eyes run particle minecraft:gust ^ ^-0.3 ^2.5 0.4 0.3 0.4 0 3
execute positioned ^ ^ ^3.5 as @e[distance=..4,tag=!sz.me,type=!minecraft:marker] run function hold_it_in:push {along:"0.0020",up:"0.75"}
