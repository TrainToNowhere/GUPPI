import {computed} from 'vue'
import {bucketLabels} from '../statsFormat'

// Shared state of a bucketed bar chart: the buckets of one stats payload
// (`props[key].buckets`), their axis labels, the grid column count and the
// dense flag (many buckets: value labels are dropped). `props` must carry the
// payload under `key` and the selected `period`.
const DENSE_BUCKETS = 20

export function useBucketChart(props, key) {
    const buckets = computed(() => props[key].buckets)
    const labels = computed(() => bucketLabels(buckets.value, props.period))
    const grid = computed(() => ({'--buckets': buckets.value.length}))
    const dense = computed(() => buckets.value.length > DENSE_BUCKETS)
    return {buckets, labels, grid, dense}
}
