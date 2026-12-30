/* RG DS RK817 PMIC power_supply compatibility shim for Wine/Box64.
 *
 * The Rockchip RK817 fuel gauge exposes voltage_avg/current_avg (not
 * voltage_now/current_now) and the charger exposes type=USB (not type=Mains).
 * Wine's ntdll/unix/system.c expects voltage_now/current_now and type=Mains,
 * otherwise GetSystemPowerStatus() reports ACLineStatus=1 / 100% full.
 * Preloaded on the Box64 wine wrapper so both Windows 7 (batmeter.dll) and
 * Windows XP (xptray) show accurate live battery percentage and charge state.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static const char *map_path(const char *p)
{
    if (!p) return p;
    if (!strcmp(p, "/sys/class/power_supply/rk817-battery/voltage_now"))
        return "/sys/class/power_supply/rk817-battery/voltage_avg";
    if (!strcmp(p, "/sys/class/power_supply/rk817-battery/current_now"))
        return "/sys/class/power_supply/rk817-battery/current_avg";
    if (!strcmp(p, "/sys/class/power_supply/rk817-charger/type"))
        return "/etc/rgds-mains-type";
    return p;
}

int open(const char *pathname, int flags, ...)
{
    static int (*real_open)(const char *, int, ...) = NULL;
    if (!real_open) real_open = dlsym(RTLD_NEXT, "open");
    mode_t mode = 0;
    if (flags & (O_CREAT | O_TMPFILE))
    {
        va_list ap;
        va_start(ap, flags);
        mode = (mode_t)va_arg(ap, int);
        va_end(ap);
        return real_open(map_path(pathname), flags, mode);
    }
    return real_open(map_path(pathname), flags);
}

int open64(const char *pathname, int flags, ...)
{
    static int (*real_open64)(const char *, int, ...) = NULL;
    if (!real_open64) real_open64 = dlsym(RTLD_NEXT, "open64");
    mode_t mode = 0;
    if (flags & (O_CREAT | O_TMPFILE))
    {
        va_list ap;
        va_start(ap, flags);
        mode = (mode_t)va_arg(ap, int);
        va_end(ap);
        return real_open64(map_path(pathname), flags, mode);
    }
    return real_open64(map_path(pathname), flags);
}

int openat(int dirfd, const char *pathname, int flags, ...)
{
    static int (*real_openat)(int, const char *, int, ...) = NULL;
    if (!real_openat) real_openat = dlsym(RTLD_NEXT, "openat");
    mode_t mode = 0;
    if (flags & (O_CREAT | O_TMPFILE))
    {
        va_list ap;
        va_start(ap, flags);
        mode = (mode_t)va_arg(ap, int);
        va_end(ap);
        return real_openat(dirfd, map_path(pathname), flags, mode);
    }
    return real_openat(dirfd, map_path(pathname), flags);
}

int openat64(int dirfd, const char *pathname, int flags, ...)
{
    static int (*real_openat64)(int, const char *, int, ...) = NULL;
    if (!real_openat64) real_openat64 = dlsym(RTLD_NEXT, "openat64");
    mode_t mode = 0;
    if (flags & (O_CREAT | O_TMPFILE))
    {
        va_list ap;
        va_start(ap, flags);
        mode = (mode_t)va_arg(ap, int);
        va_end(ap);
        return real_openat64(dirfd, map_path(pathname), flags, mode);
    }
    return real_openat64(dirfd, map_path(pathname), flags);
}

FILE *fopen(const char *pathname, const char *mode)
{
    static FILE *(*real_fopen)(const char *, const char *) = NULL;
    if (!real_fopen) real_fopen = dlsym(RTLD_NEXT, "fopen");
    return real_fopen(map_path(pathname), mode);
}

FILE *fopen64(const char *pathname, const char *mode)
{
    static FILE *(*real_fopen64)(const char *, const char *) = NULL;
    if (!real_fopen64) real_fopen64 = dlsym(RTLD_NEXT, "fopen64");
    return real_fopen64(map_path(pathname), mode);
}
