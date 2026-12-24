scoreboard players add @s sz.hold 1
# the nose tickles more and more
execute if score @s sz.hold matches 30.. anchored eyes positioned ^ ^-0.1 ^0.45 run particle minecraft:sneeze ~ ~ ~ 0.05 0.05 0.05 0 1
execute if score @s sz.hold matches 70.. anchored eyes run particle minecraft:cloud ^ ^ ^0.5 0.15 0.15 0.15 0.01 2
execute if score @s sz.hold matches 130.. run particle minecraft:gust ~ ~1 ~ 0.6 0.6 0.6 0 1
execute if score @s sz.hold matches 30 run playsound minecraft:entity.panda.pre_sneeze player @a ~ ~ ~ 1 1.2
execute if score @s sz.hold matches 70 run playsound minecraft:entity.panda.pre_sneeze player @a ~ ~ ~ 1 0.8
execute if score @s sz.hold matches 130 run playsound minecraft:entity.panda.pre_sneeze player @a ~ ~ ~ 1 0.5
