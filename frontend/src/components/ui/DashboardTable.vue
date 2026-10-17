<script setup>
defineProps({columns:{type:Array,required:true},rows:{type:Array,required:true},rowKey:{type:String,default:'id'},caption:{type:String,default:'数据列表'}});
const emit=defineEmits(['select']);
</script>
<template><div class="dashboard-table-scroll"><table class="dashboard-table"><caption class="sr-only">{{caption}}</caption><thead><tr><th v-for="column in columns" :key="column.key" :class="{'align-right':column.align==='right'}" scope="col">{{column.label}}</th></tr></thead><tbody><tr v-for="row in rows" :key="row[rowKey]" tabindex="0" :aria-label="'查看 '+row[rowKey]+' 详情'" @click="emit('select',row)" @keydown.enter="emit('select',row)"><td v-for="column in columns" :key="column.key" :class="{'align-right':column.align==='right'}"><slot :name="'cell-'+column.key" :row="row">{{row[column.key]}}</slot></td></tr></tbody></table></div></template>
