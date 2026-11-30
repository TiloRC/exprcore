const MIN_GALLOP: usize = 7;
const MAX_MINRUN: usize = 64;

#[derive(Clone, Copy, PartialEq)]
pub enum PythonSort {
    UpTo310,
    UpTo312,
    Latest,
}

#[derive(Clone, Copy)]
struct Run {
    base: usize,
    len: usize,
    power: u32,
}

struct MergeState<'a, T, E, F: FnMut(T, T) -> Result<bool, E>> {
    items: &'a mut [T],
    less: F,
    version: PythonSort,
    min_gallop: usize,
    pending: Vec<Run>,
    temp: Vec<T>,
}

pub fn sort_as_python_does<T: Copy, E>(
    version: PythonSort,
    items: &mut [T],
    less: impl FnMut(T, T) -> Result<bool, E>,
) -> Result<(), E> {
    let length = items.len();
    if length < 2 {
        return Ok(());
    }
    let mut state = MergeState { items, less, version, min_gallop: MIN_GALLOP, pending: Vec::new(), temp: Vec::new() };
    let minrun = compute_minrun(length);
    let mut low = 0;
    let mut remaining = length;
    while remaining > 0 {
        let mut run = state.count_run(low, remaining)?;
        if run < minrun {
            let forced = remaining.min(minrun);
            state.binary_sort(low, forced, run)?;
            run = forced;
        }
        if version == PythonSort::UpTo310 {
            state.pending.push(Run { base: low, len: run, power: 0 });
            state.merge_collapse()?;
        } else {
            state.found_new_run(run, length)?;
            state.pending.push(Run { base: low, len: run, power: 0 });
        }
        low += run;
        remaining -= run;
    }
    state.merge_force_collapse()
}

fn compute_minrun(mut n: usize) -> usize {
    let mut extra = 0;
    while n >= MAX_MINRUN {
        extra |= n & 1;
        n >>= 1;
    }
    n + extra
}

fn power_of_boundary(start: usize, first: usize, second: usize, length: usize) -> u32 {
    let mut result = 0;
    let mut a = 2 * start + first;
    let mut b = a + first + second;
    loop {
        result += 1;
        if a >= length {
            a -= length;
            b -= length;
        } else if b >= length {
            break;
        }
        a <<= 1;
        b <<= 1;
    }
    result
}

impl<T: Copy, E, F: FnMut(T, T) -> Result<bool, E>> MergeState<'_, T, E, F> {
    fn less(&mut self, a: T, b: T) -> Result<bool, E> {
        (self.less)(a, b)
    }

    fn binary_sort(&mut self, low: usize, n: usize, sorted: usize) -> Result<(), E> {
        for next in sorted.max(1)..n {
            let pivot = self.items[low + next];
            let (mut left, mut right) = (0, next);
            while left < right {
                let middle = (left + right) >> 1;
                if self.less(pivot, self.items[low + middle])? {
                    right = middle;
                } else {
                    left = middle + 1;
                }
            }
            self.items.copy_within(low + left..low + next, low + left + 1);
            self.items[low + left] = pivot;
        }
        Ok(())
    }

    fn next_is_smaller(&mut self, low: usize, n: usize) -> Result<bool, E> {
        self.less(self.items[low + n], self.items[low + n - 1])
    }

    fn count_run(&mut self, low: usize, remaining: usize) -> Result<usize, E> {
        if self.version != PythonSort::Latest {
            return self.count_strict_run(low, remaining);
        }
        let mut n = 1;
        while n < remaining && !self.next_is_smaller(low, n)? {
            n += 1;
        }
        if n == remaining {
            return Ok(n);
        }
        if n > 1 {
            if self.less(self.items[low], self.items[low + n - 1])? {
                return Ok(n);
            }
            self.items[low..low + n].reverse();
        }
        n += 1;
        let mut equal = 0;
        while n < remaining {
            if self.next_is_smaller(low, n)? {
                self.reverse_equal_run(low, n, &mut equal);
            } else if self.less(self.items[low + n - 1], self.items[low + n])? {
                break;
            } else {
                equal += 1;
            }
            n += 1;
        }
        self.reverse_equal_run(low, n, &mut equal);
        self.items[low..low + n].reverse();
        while n < remaining && !self.next_is_smaller(low, n)? {
            n += 1;
        }
        Ok(n)
    }

    fn count_strict_run(&mut self, low: usize, remaining: usize) -> Result<usize, E> {
        if remaining == 1 {
            return Ok(1);
        }
        let descending = self.next_is_smaller(low, 1)?;
        let mut n = 2;
        while n < remaining && self.next_is_smaller(low, n)? == descending {
            n += 1;
        }
        if descending {
            self.items[low..low + n].reverse();
        }
        Ok(n)
    }

    fn reverse_equal_run(&mut self, low: usize, n: usize, equal: &mut usize) {
        if *equal > 0 {
            let count = *equal + 1;
            self.items[low + n - count..low + n].reverse();
            *equal = 0;
        }
    }

    fn found_new_run(&mut self, second: usize, length: usize) -> Result<(), E> {
        let Some(last) = self.pending.last() else { return Ok(()) };
        let power = power_of_boundary(last.base, last.len, second, length);
        while self.pending.len() > 1 && self.pending[self.pending.len() - 2].power > power {
            self.merge_at(self.pending.len() - 2)?;
        }
        let last = self.pending.len() - 1;
        self.pending[last].power = power;
        Ok(())
    }

    fn merge_collapse(&mut self) -> Result<(), E> {
        while self.pending.len() > 1 {
            let p = &self.pending;
            let mut n = p.len() - 2;
            if (n > 0 && p[n - 1].len <= p[n].len + p[n + 1].len) || (n > 1 && p[n - 2].len <= p[n - 1].len + p[n].len) {
                if p[n - 1].len < p[n + 1].len {
                    n -= 1;
                }
            } else if p[n].len > p[n + 1].len {
                break;
            }
            self.merge_at(n)?;
        }
        Ok(())
    }

    fn merge_force_collapse(&mut self) -> Result<(), E> {
        while self.pending.len() > 1 {
            let mut n = self.pending.len() - 2;
            if n > 0 && self.pending[n - 1].len < self.pending[n + 1].len {
                n -= 1;
            }
            self.merge_at(n)?;
        }
        Ok(())
    }

    fn merge_at(&mut self, i: usize) -> Result<(), E> {
        let (mut base_a, mut len_a) = (self.pending[i].base, self.pending[i].len);
        let (base_b, len_b) = (self.pending[i + 1].base, self.pending[i + 1].len);
        self.pending[i].len = len_a + len_b;
        if i + 3 == self.pending.len() {
            self.pending[i + 1] = self.pending[i + 2];
        }
        self.pending.pop();
        let key = self.items[base_b];
        let skipped = self.gallop_right_in_items(key, base_a, len_a, 0)?;
        base_a += skipped;
        len_a -= skipped;
        if len_a == 0 {
            return Ok(());
        }
        let key = self.items[base_a + len_a - 1];
        let len_b = self.gallop_left_in_items(key, base_b, len_b, len_b - 1)?;
        if len_b == 0 {
            return Ok(());
        }
        if len_a <= len_b {
            self.merge_low(base_a, len_a, base_b, len_b)
        } else {
            self.merge_high(base_a, len_a, base_b, len_b)
        }
    }

    fn gallop_left_in_items(&mut self, key: T, base: usize, n: usize, hint: usize) -> Result<usize, E> {
        let items = &*self.items;
        gallop_left(&mut self.less, key, |i| items[base + i], n, hint)
    }

    fn gallop_right_in_items(&mut self, key: T, base: usize, n: usize, hint: usize) -> Result<usize, E> {
        let items = &*self.items;
        gallop_right(&mut self.less, key, |i| items[base + i], n, hint)
    }

    fn merge_low(&mut self, base_a: usize, mut len_a: usize, base_b: usize, mut len_b: usize) -> Result<(), E> {
        self.temp.clear();
        self.temp.extend_from_slice(&self.items[base_a..base_a + len_a]);
        let (mut a, mut b, mut dest) = (0, base_b, base_a);
        self.items[dest] = self.items[b];
        dest += 1;
        b += 1;
        len_b -= 1;
        if len_b == 0 {
            return self.finish_low(a, len_a, dest);
        }
        if len_a == 1 {
            return self.copy_b_then_last_a(a, b, len_b, dest);
        }
        let mut min_gallop = self.min_gallop;
        loop {
            let (mut count_a, mut count_b) = (0, 0);
            loop {
                if self.less(self.items[b], self.temp[a])? {
                    self.items[dest] = self.items[b];
                    dest += 1;
                    b += 1;
                    count_b += 1;
                    count_a = 0;
                    len_b -= 1;
                    if len_b == 0 {
                        return self.finish_low(a, len_a, dest);
                    }
                    if count_b >= min_gallop {
                        break;
                    }
                } else {
                    self.items[dest] = self.temp[a];
                    dest += 1;
                    a += 1;
                    count_a += 1;
                    count_b = 0;
                    len_a -= 1;
                    if len_a == 1 {
                        return self.copy_b_then_last_a(a, b, len_b, dest);
                    }
                    if count_a >= min_gallop {
                        break;
                    }
                }
            }
            min_gallop += 1;
            loop {
                min_gallop -= usize::from(min_gallop > 1);
                self.min_gallop = min_gallop;
                let key = self.items[b];
                let temp = &self.temp;
                count_a = gallop_right(&mut self.less, key, |i| temp[a + i], len_a, 0)?;
                if count_a > 0 {
                    self.items[dest..dest + count_a].copy_from_slice(&self.temp[a..a + count_a]);
                    dest += count_a;
                    a += count_a;
                    len_a -= count_a;
                    if len_a == 1 {
                        return self.copy_b_then_last_a(a, b, len_b, dest);
                    }
                    if len_a == 0 {
                        return self.finish_low(a, len_a, dest);
                    }
                }
                self.items[dest] = self.items[b];
                dest += 1;
                b += 1;
                len_b -= 1;
                if len_b == 0 {
                    return self.finish_low(a, len_a, dest);
                }
                let key = self.temp[a];
                let items = &*self.items;
                count_b = gallop_left(&mut self.less, key, |i| items[b + i], len_b, 0)?;
                if count_b > 0 {
                    self.items.copy_within(b..b + count_b, dest);
                    dest += count_b;
                    b += count_b;
                    len_b -= count_b;
                    if len_b == 0 {
                        return self.finish_low(a, len_a, dest);
                    }
                }
                self.items[dest] = self.temp[a];
                dest += 1;
                a += 1;
                len_a -= 1;
                if len_a == 1 {
                    return self.copy_b_then_last_a(a, b, len_b, dest);
                }
                if count_a < MIN_GALLOP && count_b < MIN_GALLOP {
                    break;
                }
            }
            min_gallop += 1;
            self.min_gallop = min_gallop;
        }
    }

    fn finish_low(&mut self, a: usize, len_a: usize, dest: usize) -> Result<(), E> {
        self.items[dest..dest + len_a].copy_from_slice(&self.temp[a..a + len_a]);
        Ok(())
    }

    fn copy_b_then_last_a(&mut self, a: usize, b: usize, len_b: usize, dest: usize) -> Result<(), E> {
        self.items.copy_within(b..b + len_b, dest);
        self.items[dest + len_b] = self.temp[a];
        Ok(())
    }

    fn merge_high(&mut self, base_a: usize, mut len_a: usize, base_b: usize, mut len_b: usize) -> Result<(), E> {
        self.temp.clear();
        self.temp.extend_from_slice(&self.items[base_b..base_b + len_b]);
        let mut dest = (base_b + len_b - 1) as isize;
        let mut a = (base_a + len_a - 1) as isize;
        let mut b = len_b as isize - 1;
        self.items[dest as usize] = self.items[a as usize];
        dest -= 1;
        a -= 1;
        len_a -= 1;
        if len_a == 0 {
            return self.finish_high(len_b, dest);
        }
        if len_b == 1 {
            return self.copy_a_then_first_b(a, b, len_a, dest);
        }
        let mut min_gallop = self.min_gallop;
        loop {
            let (mut count_a, mut count_b) = (0, 0);
            loop {
                if self.less(self.temp[b as usize], self.items[a as usize])? {
                    self.items[dest as usize] = self.items[a as usize];
                    dest -= 1;
                    a -= 1;
                    count_a += 1;
                    count_b = 0;
                    len_a -= 1;
                    if len_a == 0 {
                        return self.finish_high(len_b, dest);
                    }
                    if count_a >= min_gallop {
                        break;
                    }
                } else {
                    self.items[dest as usize] = self.temp[b as usize];
                    dest -= 1;
                    b -= 1;
                    count_b += 1;
                    count_a = 0;
                    len_b -= 1;
                    if len_b == 1 {
                        return self.copy_a_then_first_b(a, b, len_a, dest);
                    }
                    if count_b >= min_gallop {
                        break;
                    }
                }
            }
            min_gallop += 1;
            loop {
                min_gallop -= usize::from(min_gallop > 1);
                self.min_gallop = min_gallop;
                let key = self.temp[b as usize];
                let items = &*self.items;
                let position = gallop_right(&mut self.less, key, |i| items[base_a + i], len_a, len_a - 1)?;
                count_a = len_a - position;
                if count_a > 0 {
                    dest -= count_a as isize;
                    a -= count_a as isize;
                    let (from, to) = ((a + 1) as usize, (dest + 1) as usize);
                    self.items.copy_within(from..from + count_a, to);
                    len_a -= count_a;
                    if len_a == 0 {
                        return self.finish_high(len_b, dest);
                    }
                }
                self.items[dest as usize] = self.temp[b as usize];
                dest -= 1;
                b -= 1;
                len_b -= 1;
                if len_b == 1 {
                    return self.copy_a_then_first_b(a, b, len_a, dest);
                }
                let key = self.items[a as usize];
                let temp = &self.temp;
                let position = gallop_left(&mut self.less, key, |i| temp[i], len_b, len_b - 1)?;
                count_b = len_b - position;
                if count_b > 0 {
                    dest -= count_b as isize;
                    b -= count_b as isize;
                    let (from, to) = ((b + 1) as usize, (dest + 1) as usize);
                    self.items[to..to + count_b].copy_from_slice(&self.temp[from..from + count_b]);
                    len_b -= count_b;
                    if len_b == 1 {
                        return self.copy_a_then_first_b(a, b, len_a, dest);
                    }
                    if len_b == 0 {
                        return self.finish_high(len_b, dest);
                    }
                }
                self.items[dest as usize] = self.items[a as usize];
                dest -= 1;
                a -= 1;
                len_a -= 1;
                if len_a == 0 {
                    return self.finish_high(len_b, dest);
                }
                if count_a < MIN_GALLOP && count_b < MIN_GALLOP {
                    break;
                }
            }
            min_gallop += 1;
            self.min_gallop = min_gallop;
        }
    }

    fn finish_high(&mut self, len_b: usize, dest: isize) -> Result<(), E> {
        if len_b > 0 {
            let to = (dest + 1) as usize - len_b;
            self.items[to..to + len_b].copy_from_slice(&self.temp[..len_b]);
        }
        Ok(())
    }

    fn copy_a_then_first_b(&mut self, a: isize, b: isize, len_a: usize, dest: isize) -> Result<(), E> {
        let from = (a + 1) as usize - len_a;
        let to = (dest + 1) as usize - len_a;
        self.items.copy_within(from..from + len_a, to);
        self.items[to - 1] = self.temp[b as usize];
        Ok(())
    }
}

fn gallop_left<T: Copy, E>(
    less: &mut impl FnMut(T, T) -> Result<bool, E>,
    key: T,
    at: impl Fn(usize) -> T,
    n: usize,
    hint: usize,
) -> Result<usize, E> {
    let (n, hint) = (n as isize, hint as isize);
    let item = |i: isize| at(i as usize);
    let (mut last, mut offset): (isize, isize) = (0, 1);
    if less(item(hint), key)? {
        let max_offset = n - hint;
        while offset < max_offset {
            if less(item(hint + offset), key)? {
                last = offset;
                offset = (offset << 1) + 1;
            } else {
                break;
            }
        }
        offset = offset.min(max_offset);
        last += hint;
        offset += hint;
    } else {
        let max_offset = hint + 1;
        while offset < max_offset {
            if less(item(hint - offset), key)? {
                break;
            }
            last = offset;
            offset = (offset << 1) + 1;
        }
        offset = offset.min(max_offset);
        (last, offset) = (hint - offset, hint - last);
    }
    last += 1;
    while last < offset {
        let middle = last + ((offset - last) >> 1);
        if less(item(middle), key)? {
            last = middle + 1;
        } else {
            offset = middle;
        }
    }
    Ok(offset as usize)
}

fn gallop_right<T: Copy, E>(
    less: &mut impl FnMut(T, T) -> Result<bool, E>,
    key: T,
    at: impl Fn(usize) -> T,
    n: usize,
    hint: usize,
) -> Result<usize, E> {
    let (n, hint) = (n as isize, hint as isize);
    let item = |i: isize| at(i as usize);
    let (mut last, mut offset): (isize, isize) = (0, 1);
    if less(key, item(hint))? {
        let max_offset = hint + 1;
        while offset < max_offset {
            if less(key, item(hint - offset))? {
                last = offset;
                offset = (offset << 1) + 1;
            } else {
                break;
            }
        }
        offset = offset.min(max_offset);
        (last, offset) = (hint - offset, hint - last);
    } else {
        let max_offset = n - hint;
        while offset < max_offset {
            if less(key, item(hint + offset))? {
                break;
            }
            last = offset;
            offset = (offset << 1) + 1;
        }
        offset = offset.min(max_offset);
        last += hint;
        offset += hint;
    }
    last += 1;
    while last < offset {
        let middle = last + ((offset - last) >> 1);
        if less(key, item(middle))? {
            offset = middle;
        } else {
            last = middle + 1;
        }
    }
    Ok(offset as usize)
}
