playsound minecraft:entity.panda.sneeze player @a ~ ~ ~ 2 0.5
playsound minecraft:entity.dragon_fireball.explode player @a ~ ~ ~ 2 0.6
execute anchored eyes run particle minecraft:sneeze ^ ^-0.1 ^2 1 1 1 0.2 300
execute anchored eyes run particle minecraft:gust_emitter_large ^ ^ ^5
effect give @s minecraft:resistance 5 4 true
effect give @s minecraft:slow_falling 4 0 true
execute positioned ^ ^1 ^12 run summon minecraft:tnt ~ ~ ~ {fuse:0s,explosion_power:12.0f}
execute positioned ^ ^ ^10 as @e[distance=..14,tag=!sz.me,type=!minecraft:marker,type=!minecraft:tnt] run function hold_it_in:push {along:"0.0040",up:"1.4"}
