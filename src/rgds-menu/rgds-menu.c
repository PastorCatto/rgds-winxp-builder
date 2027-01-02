/* rgds-menu.dll: "Performance Tuner", "Handheld Console" and "Bottom screen off" on the XP desktop's
 * right-click menu, as a shell context menu handler (XP's desktop shows no
 * plain registry verbs). Public Win32 and shell APIs only.
 *
 * Both items start a Linux program through win4wine's linux-launch.exe.
 */
#define UNICODE
#define _UNICODE
#define CINTERFACE
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <shlobj.h>

static const CLSID CLSID_RgdsMenu =
    {0x8e0b5a52, 0x3c1d, 0x4b9e, {0x9a, 0x4f, 0x52, 0x47, 0x44, 0x53, 0x00, 0x01}};

static const struct {
    const WCHAR *label;
    const WCHAR *arguments;
} ITEMS[] = {
    {L"Performance Tuner", L"\"/usr/local/bin/rgds-tuner.py\""},
    {L"Handheld Console", L"\"/usr/local/bin/rgds-console.py\""},
    {L"Bottom screen off", L"\"/usr/local/bin/rgds-console.py\" --bottom-off"},
};
#define ITEM_COUNT (sizeof ITEMS / sizeof ITEMS[0])

static LONG objects;

typedef struct {
    IShellExtInit init;
    IContextMenu menu;
    LONG references;
    BOOL desktop;               /* the menu is the desktop's, not a folder's */
} Handler;

static Handler *from_init(IShellExtInit *i) { return CONTAINING_RECORD(i, Handler, init); }
static Handler *from_menu(IContextMenu *m) { return CONTAINING_RECORD(m, Handler, menu); }

static HRESULT query(Handler *h, REFIID iid, void **out)
{
    if (IsEqualIID(iid, &IID_IUnknown) || IsEqualIID(iid, &IID_IShellExtInit))
        *out = &h->init;
    else if (IsEqualIID(iid, &IID_IContextMenu))
        *out = &h->menu;
    else {
        *out = NULL;
        return E_NOINTERFACE;
    }
    InterlockedIncrement(&h->references);
    return S_OK;
}

static ULONG release(Handler *h)
{
    ULONG left = InterlockedDecrement(&h->references);
    if (!left) {
        HeapFree(GetProcessHeap(), 0, h);
        InterlockedDecrement(&objects);
    }
    return left;
}

static HRESULT WINAPI init_query(IShellExtInit *i, REFIID iid, void **out) { return query(from_init(i), iid, out); }
static ULONG WINAPI init_add(IShellExtInit *i) { return InterlockedIncrement(&from_init(i)->references); }
static ULONG WINAPI init_release(IShellExtInit *i) { return release(from_init(i)); }

static HRESULT WINAPI init_initialize(IShellExtInit *i, LPCITEMIDLIST folder, IDataObject *data, HKEY key)
{
    WCHAR path[MAX_PATH], desktop[MAX_PATH];
    (void) data;
    (void) key;
    from_init(i)->desktop = folder && SHGetPathFromIDListW(folder, path)
        && SUCCEEDED(SHGetFolderPathW(NULL, CSIDL_DESKTOPDIRECTORY, NULL, 0, desktop))
        && !lstrcmpiW(path, desktop);
    return S_OK;
}

static HRESULT WINAPI menu_query(IContextMenu *m, REFIID iid, void **out) { return query(from_menu(m), iid, out); }
static ULONG WINAPI menu_add(IContextMenu *m) { return InterlockedIncrement(&from_menu(m)->references); }
static ULONG WINAPI menu_release(IContextMenu *m) { return release(from_menu(m)); }

static HRESULT WINAPI menu_items(IContextMenu *m, HMENU menu, UINT at, UINT first, UINT last, UINT flags)
{
    UINT i;
    if ((flags & CMF_DEFAULTONLY) || !from_menu(m)->desktop || first + ITEM_COUNT - 1 > last)
        return MAKE_HRESULT(SEVERITY_SUCCESS, 0, 0);
    for (i = 0; i < ITEM_COUNT; i++)
        InsertMenuW(menu, at + i, MF_BYPOSITION | MF_STRING, first + i, ITEMS[i].label);
    return MAKE_HRESULT(SEVERITY_SUCCESS, 0, ITEM_COUNT);
}

static HRESULT WINAPI menu_invoke(IContextMenu *m, LPCMINVOKECOMMANDINFO info)
{
    WCHAR command[256];
    STARTUPINFOW startup = {sizeof startup};
    PROCESS_INFORMATION process;
    UINT_PTR item = (UINT_PTR) info->lpVerb;
    (void) m;

    /* a verb given by name has a pointer here, not an item number */
    if (HIWORD(item) || item >= ITEM_COUNT)
        return E_INVALIDARG;
    wsprintfW(command, L"\"C:\\xp\\bin\\linux-launch.exe\" %s", ITEMS[item].arguments);
    if (!CreateProcessW(NULL, command, NULL, NULL, FALSE, 0, NULL, L"C:\\", &startup, &process))
        return HRESULT_FROM_WIN32(GetLastError());
    CloseHandle(process.hThread);
    CloseHandle(process.hProcess);
    return S_OK;
}

static HRESULT WINAPI menu_string(IContextMenu *m, UINT_PTR id, UINT type, UINT *reserved, LPSTR name, UINT size)
{
    (void) m; (void) id; (void) type; (void) reserved; (void) name; (void) size;
    return E_NOTIMPL;
}

static IShellExtInitVtbl init_table = {init_query, init_add, init_release, init_initialize};
static IContextMenuVtbl menu_table = {menu_query, menu_add, menu_release, menu_items, menu_invoke, menu_string};

static HRESULT WINAPI factory_query(IClassFactory *f, REFIID iid, void **out)
{
    if (IsEqualIID(iid, &IID_IUnknown) || IsEqualIID(iid, &IID_IClassFactory)) {
        *out = f;
        return S_OK;
    }
    *out = NULL;
    return E_NOINTERFACE;
}
static ULONG WINAPI factory_add(IClassFactory *f) { (void) f; return 2; }
static ULONG WINAPI factory_release(IClassFactory *f) { (void) f; return 1; }

static HRESULT WINAPI factory_create(IClassFactory *f, IUnknown *outer, REFIID iid, void **out)
{
    Handler *h;
    HRESULT result;
    (void) f;
    *out = NULL;
    if (outer)
        return CLASS_E_NOAGGREGATION;
    h = HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof *h);
    if (!h)
        return E_OUTOFMEMORY;
    h->init.lpVtbl = &init_table;
    h->menu.lpVtbl = &menu_table;
    h->references = 1;
    InterlockedIncrement(&objects);
    result = query(h, iid, out);
    release(h);
    return result;
}

static HRESULT WINAPI factory_lock(IClassFactory *f, BOOL lock)
{
    (void) f;
    if (lock) InterlockedIncrement(&objects);
    else InterlockedDecrement(&objects);
    return S_OK;
}

static IClassFactoryVtbl factory_table = {factory_query, factory_add, factory_release, factory_create, factory_lock};
static IClassFactory factory = {&factory_table};

HRESULT WINAPI DllGetClassObject(REFCLSID clsid, REFIID iid, void **out)
{
    *out = NULL;
    if (!IsEqualCLSID(clsid, &CLSID_RgdsMenu))
        return CLASS_E_CLASSNOTAVAILABLE;
    return factory_query(&factory, iid, out);
}

HRESULT WINAPI DllCanUnloadNow(void)
{
    return objects ? S_FALSE : S_OK;
}
