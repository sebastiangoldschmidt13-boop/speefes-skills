execute store success score #down sz.n if predicate {type:"minecraft:entity_properties",entity:"this",predicate:{"minecraft:flags":{is_sneaking:true}}}
execute if score #down sz.n matches 1 run function hold_it_in:holding
execute if score #down sz.n matches 0 if score @s sz.hold matches 6.. run function hold_it_in:release
execute if score #down sz.n matches 0 run scoreboard players set @s sz.hold 0
