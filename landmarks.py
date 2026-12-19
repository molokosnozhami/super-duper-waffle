"""Original 3D landmark models for Ocean Notes; y up, facades face +z."""
from functools import lru_cache
from math import cos, sin, tau

import numpy as np


class Model:
    def __init__(self):
        self.v, self.n, self.c = [], [], []

    def face(self, points, color):
        p = np.asarray(points, dtype=np.float64)
        n = np.cross(p[1]-p[0], p[2]-p[0])
        length = np.linalg.norm(n)
        if length < 1e-10:
            return
        for i in range(1, len(p)-1):
            self.v.extend((p[0], p[i], p[i+1]))
            self.n.extend((n/length,)*3)
            self.c.extend((color,)*3)

    def box(self, x, y, z, w, h, d, color):
        a,b=x-w/2,x+w/2
        e,f=z-d/2,z+d/2
        t=y+h
        self.face([(a,y,f),(b,y,f),(b,t,f),(a,t,f)], color)
        self.face([(b,y,e),(a,y,e),(a,t,e),(b,t,e)], color)
        self.face([(b,y,f),(b,y,e),(b,t,e),(b,t,f)], color)
        self.face([(a,y,e),(a,y,f),(a,t,f),(a,t,e)], color)
        self.face([(a,t,f),(b,t,f),(b,t,e),(a,t,e)], color)
        self.face([(a,y,e),(b,y,e),(b,y,f),(a,y,f)], color)

    def column(self, x, z, rings, color, sides=12):
        # Elliptical sections allow tapered boots, columns, and clothing.
        layers = [[(x+rx*cos(i*tau/sides), y, z+rz*sin(i*tau/sides))
                   for i in range(sides)] for y,rx,rz in rings]
        for lo, hi in zip(layers,layers[1:]):
            for i in range(sides):
                j=(i+1)%sides
                self.face([lo[i],hi[i],hi[j],lo[j]], color)
        self.face(layers[-1][::-1], color)
        self.face(layers[0], color)

    def gable(self, x, y, z, w, rise, d, color):
        a,b=x-w/2,x+w/2
        e,f=z-d/2,z+d/2
        self.face([(a,y,f),(b,y,f),(x,y+rise,f)],color)
        self.face([(b,y,e),(a,y,e),(x,y+rise,e)],color)
        self.face([(a,y,e),(a,y,f),(x,y+rise,f),(x,y+rise,e)],color)
        self.face([(b,y,f),(b,y,e),(x,y+rise,e),(x,y+rise,f)],color)

    def ellipsoid(self, center, radii, color, direction=None, rings=12, sides=20):
        # Smooth normals transformed by the inverse radii (rather than flat
        # facets), so the carved parts of the monument catch shallow light.
        matrix = np.eye(3)
        if direction is not None:
            v = np.asarray(direction, dtype=float)
            v /= np.linalg.norm(v)
            ref = np.array([0,0,1.]) if abs(v[2]) < .95 else np.array([1.,0,0])
            u = np.cross(v, ref)
            u /= np.linalg.norm(u)
            matrix = np.column_stack((u, v, np.cross(u,v)))
        grid = []
        for j in range(rings+1):
            t = np.pi*j/rings
            grid.append([np.array([sin(t)*cos(i*tau/sides),cos(t),sin(t)*sin(i*tau/sides)])
                         for i in range(sides)])
        for k in range(rings):
            for i in range(sides):
                j=(i+1)%sides
                a,b,c,d=grid[k][i],grid[k][j],grid[k+1][j],grid[k+1][i]
                for tri in ((a,b,d),(b,c,d)):
                    if np.linalg.norm(np.cross(tri[1]-tri[0],tri[2]-tri[0])) < 1e-10:
                        continue
                    for v in tri:
                        n = matrix @ (v/radii)
                        self.v.append(matrix @ (v*radii)+center)
                        self.n.append(n/np.linalg.norm(n))
                        self.c.append(color)

    def limb(self, start, end, width, depth, color):
        a,b=np.asarray(start),np.asarray(end)
        self.ellipsoid((a+b)/2, (width,np.linalg.norm(b-a)/2+width*.50,depth),color,b-a,6,12)

    def loft(self, sections, color, sides=18, *, orient=False, exponent=None, sculpt=None):
        """Continuous rounded surface through tailored cross-sections.

        Longitudinal normals follow the changing profile, so the transitions
        at knees, ankles, elbows, and shoulders do not introduce mesh seams.
        """
        centers = np.array([s[:3] for s in sections], dtype=float)
        grid = []
        for j, (center, (_, _, _, rx, rz)) in enumerate(zip(centers, sections)):
            u, w = np.array([1.,0,0]), np.array([0.,0,1.])
            if orient:
                axis = centers[min(j+1,len(centers)-1)] - centers[max(j-1,0)]
                axis /= np.linalg.norm(axis)
                u = np.cross(axis, (0,0,1))
                u /= np.linalg.norm(u)
                w = np.cross(u, axis)
            def at(angle):
                a, b = cos(angle), sin(angle)
                if exponent is not None:
                    power = exponent(center[1])
                    a, b = np.copysign(abs(a)**power,a), np.copysign(abs(b)**power,b)
                point = center+rx*a*u+rz*b*w
                return sculpt(point, angle) if sculpt is not None else point
            grid.append([at(i*tau/sides) for i in range(sides)])
        normals = []
        for j, row in enumerate(grid):
            ring = []
            for i, point in enumerate(row):
                across = row[(i+1)%sides] - row[(i-1)%sides]
                along = grid[min(j+1,len(grid)-1)][i] - grid[max(j-1,0)][i]
                n = np.cross(along, across)
                ring.append(n / np.linalg.norm(n))
            normals.append(ring)
        for k in range(len(grid)-1):
            for i in range(sides):
                j=(i+1)%sides
                for indices in (((k,i),(k+1,i),(k+1,j)), ((k,i),(k+1,j),(k,j))):
                    points = [grid[layer][spoke] for layer, spoke in indices]
                    tri_normals = [normals[layer][spoke] for layer, spoke in indices]
                    cross = np.cross(points[1]-points[0], points[2]-points[0])
                    length = np.linalg.norm(cross)
                    if length < 1e-10:
                        continue
                    if any(np.dot(cross,n) <= 0 for n in tri_normals):
                        tri_normals = [cross/length]*3
                    self.v.extend(points)
                    self.n.extend(tri_normals)
                    self.c.extend([color]*3)
        self.face(grid[0],color)
        self.face(grid[-1][::-1],color)

    def window(self, x, y, z, w, h, trim, pane, grille=True):
        self.box(x,y,z,w,h,.014,trim)
        if pane == GLASS and (round(x*47) + round(y*37)) % 3 != 1:
            pane = LIT_GLASS
        self.box(x,y+.010,z+.010,w*.69,h-.020,.009,pane)
        if grille:
            self.box(x,y+.010,z+.016,w*.09,h-.020,.005,trim)
            self.box(x,y+h*.54,z+.016,w*.72,.008,.005,trim)
        self.box(x,y-.008,z+.012,w*1.12,.011,.021,trim)


STUCCO=(.84,.76,.61)
IVORY=(.93,.89,.76)
TILE=(.40,.19,.16)
GLASS=(.21,.36,.42)
SCULPTURE_SWATCHES=((.48,.49,.41),(.53,.54,.45),(.43,.44,.37),(.36,.37,.31))
# Reserved warm glazing: renderer treats this swatch as night-emissive.
LIT_GLASS=(0.98, 0.72, 0.36)
OAK=(.44,.28,.16)
STONE=(.61,.62,.56)
MORTAR=(.42,.45,.43)
METAL=(.25,.36,.38)


def _manor(m, extra):
    m.box(0,0,0,.84,.05,.53,STONE)
    for x in (-.26,.26):
        m.box(x,.05,-.015,.32,.27,.39,STUCCO)
        m.gable(x,.32,-.015,.35,.095,.43,TILE)
        for dx in (-.09,.00,.09):
            m.window(x+dx,.14,.181,.060,.111,IVORY,GLASS)
    m.box(0,.05,.024,.27,.37,.45,STUCCO)
    m.gable(0,.42,.025,.32,.13,.50,TILE)
    m.box(0,.054,.283,.255,.022,.14,IVORY)
    m.box(0,.025,.336,.28,.029,.064,STONE)
    m.box(0,.081,.256,.087,.162,.024,OAK)
    for x in (-.106,.106):
        m.column(x,.294,[(.076,.023,.023),(.10,.017,.017),
                         (.245,.015,.015),(.257,.024,.024)],IVORY)
    m.box(0,.25,.295,.25,.021,.12,IVORY)
    m.gable(0,.27,.298,.25,.057,.12,IVORY)
    m.window(0,.335,.25,.083,.061,IVORY,GLASS)
    if extra:
        for x in (-.28,.28):
            m.box(x,.337,-.083,.038,.115,.041,STONE)
            m.box(x,.444,-.083,.051,.014,.050,IVORY)


def _izba(m, extra):
    m.box(0,0,0,.58,.048,.48,STONE)
    m.box(0,.04,0,.53,.288,.43,OAK)
    for i in range(8):
        y=.056+i*.034
        m.limb((-.276,y,.211),(.276,y,.211),.018,.017,
               (.54,.34,.19) if i%2 else (.48,.30,.15))
        m.limb((-.276,y,-.211),(.276,y,-.211),.018,.017,OAK)
        for x in (-.266,.266):
            m.limb((x,y,-.236),(x,y,.236),.017,.017,(.51,.32,.17))
    m.gable(0,.322,0,.65,.225,.53,(.23,.25,.23))
    for z in np.linspace(-.24,.24,7+extra):
        for x in (-1,1):
            m.limb((x*.302,.339,z),(x*.016,.542,z),.004,.006,(.37,.39,.33))
    m.box(.13,.41,-.09,.06,.153,.061,STONE)
    m.box(.13,.55,-.09,.08,.019,.077,MORTAR)
    for x in (-.153,.125):
        m.window(x,.136,.233,.092,.102,(.69,.75,.68),GLASS)
        m.gable(x,.238,.246,.119,.034,.025,(.69,.75,.68))
    m.box(-.008,.046,.242,.079,.159,.036,(.31,.24,.17))
    m.box(-.008,.027,.275,.127,.025,.10,STONE)
    m.window(0,.37,.265,.059,.067,(.69,.75,.68),GLASS,False)


def _castle(m, extra):
    m.box(0,0,0,.76,.048,.58,MORTAR)
    m.box(0,.046,0,.666,.232,.502,STONE)
    m.box(0,.045,-.065,.36,.401,.30,STONE)
    m.gable(0,.444,-.065,.42,.146,.36,(.38,.29,.26))
    for x in (-.306,.306):
        for z in (-.213,.213):
            m.column(x,z,[(.025,.105,.105),(.30,.078,.078),(.32,.096,.096),
                          (.368,.096,.096)],STONE,14)
            m.column(x,z,[(.299,.093,.093),(.323,.105,.105),(.342,.105,.105)],MORTAR,14)
            for i in range(8):
                t=tau*i/8
                m.box(x+.080*cos(t),.353,z+.080*sin(t),.034,.046,.034,STONE)
            if z > 0:
                m.window(x,.20,z+.076,.029,.070,STONE,MORTAR,False)
    for x in (-.19,-.12,-.05,.05,.12,.19):
        m.box(x,.27,.253,.039,.037,.036,STONE)
    m.box(0,.045,.268,.141,.129,.034,OAK)
    m.column(0,.267,[(.16,.071,.016),(.202,.065,.016),(.224,.039,.016),
                    (.23,.008,.016)],OAK,16)
    for x in (-.19,.19):
        m.window(x,.141,.256,.028,.060,STONE,MORTAR,False)
    for i in range(extra):
        x=-.22+i*.108
        m.box(x,.084,.257,.076,.008,.009,MORTAR)


def _tower(m, extra):
    m.column(0,0,[(0,.215,.215),(.042,.215,.215),(.074,.17,.17),
          (.58,.107,.107),(.616,.145,.145),(.683,.144,.144)],STONE,18)
    for y,r in ((.079,.176),(.238,.155),(.438,.133),(.596,.142),(.671,.151)):
        m.column(0,0,[(y,r,r),(y+.017,r,r)],MORTAR,18)
    m.column(0,0,[(.689,.161,.161),(.79,.106,.106),
          (.914,.044,.044),(.995,.007,.007)],( .33,.28,.26),18)
    m.ellipsoid((0,1.01,0),(.016,.017,.016),(.64,.54,.31))
    for y,z in ((.135,.162),(.31,.142),(.49,.12)):
        m.window(0,y,z,.048,.077,STONE,GLASS,False)
    m.window(0,.619,.145,.061,.042,STONE,MORTAR,False)
    for n in range(extra):
        m.box(.07*(1 if n%2 else -1),.115+n*.086,.109,.029,.015,.05,MORTAR)


def _skyscraper(m, extra):
    m.box(0,0,0,.63,.054,.49,STONE)
    for y,h,w,d in ((.053,.168,.52,.396),(.221,.506,.414,.32),
                    (.727,.197,.306,.237),(.924,.149,.206,.149)):
        m.box(0,y,0,w,h,d,(.28,.43,.48))
        m.box(0,y+h-.018,0,w+.022,.024,d+.024,METAL)
        for sign in (-1,1):
            for x in (-.43,-.14,.14,.43):
                m.box(x*w,y,sign*(d/2+.009),.010,h,.014,(.66,.72,.68))
            for z in (-.44,-.15,.15,.44):
                m.box(sign*(w/2+.009),y,z*d,.014,h,.011,(.66,.72,.68))
        rows=max(2,round(h*(17+extra)))
        for j in range(rows):
            yy=y+(j+.16)*h/rows
            for sign in (-1,1):
                m.box(0,yy,sign*(d/2+.006),w,.008,.012,METAL)
                m.box(sign*(w/2+.006),yy,0,.012,.008,d,METAL)
            if j % 3 != 1:
                x = w * (.23 if j % 2 else -.23)
                m.box(x,yy+.013,d/2+.003,w*.16,h/rows*.61,.010,LIT_GLASS)
                m.box(-x,yy+.013,-d/2-.003,w*.16,h/rows*.61,.010,LIT_GLASS)
    m.box(0,.058,.205,.117,.120,.024,METAL)
    m.box(0,.172,.224,.24,.014,.098,(.72,.75,.67))
    m.column(0,0,[(1.063,.026,.026),(1.205,.008,.008)],STONE,12)


def _portrait(model, metal, shadow):
    """Fit a neutral anatomical head to the bronze figure without texture maps."""
    from pathlib import Path

    path = Path(__file__).with_name('assets') / 'portrait-base.obj'
    if not path.is_file():
        return False
    points, faces = [], []
    for line in path.read_text(encoding='utf-8').splitlines():
        kind, *values = line.split()
        if kind == 'v':
            points.append(tuple(map(float, values)))
        elif kind == 'f':
            faces.append(tuple(int(index)-1 for index in values))
    v = np.array(points)
    f = np.array(faces)
    x,y,z = v.T.copy()
    # Broad forehead, strong cheekbones, mature narrowing at the jaw.
    face = np.clip((z-.60)/.65,0.,1.)
    upper = np.exp(-((y-7.86)/.40)**2)
    cheeks = np.exp(-((y-7.07)/.25)**2)
    jaw = np.exp(-((y-6.77)/.22)**2)
    v[:,0] = .011 + x*(.050+.006*upper+.003*cheeks-.004*jaw)
    v[:,1] = .958 + (y-6.18)*.070 - .006*jaw*face
    v[:,2] = -.022 + (z-.62)*.051 + face*(.004*cheeks-.002*jaw)
    t = v[f]
    nc = np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
    good = np.linalg.norm(nc,axis=1)>1.e-10
    f,nc=f[good],nc[good]
    n = np.zeros_like(v)
    for k in range(3):
        np.add.at(n,f[:,k],nc)
    n /= np.maximum(np.linalg.norm(n,axis=1)[:,None],1.e-10)
    tri_normals = n[f].copy()
    turns = np.sum(tri_normals*nc[:,None],axis=2) <= 0
    tri_normals[turns] = np.broadcast_to(
        (nc / np.linalg.norm(nc,axis=1)[:,None])[:,None], tri_normals.shape)[turns]
    cx,cy,cz = np.mean(np.column_stack((x,y,z))[f],axis=1).T
    # Sculptural shadow only: avoid a flat painted-on beard texture.
    cheek_zone = (cz > 1.26) & (np.abs(cx)<.253)
    goatee = cheek_zone & (cy < 6.81) & (cy > 6.51) & (np.abs(cx)<.20)
    moustache = cheek_zone & (cy > 6.815) & (cy < 6.99)
    colors = np.where((goatee|moustache)[:,None], shadow, metal)
    model.v.extend(v[f].reshape(-1,3))
    model.n.extend(tri_normals.reshape(-1,3))
    model.c.extend(np.repeat(colors,3,axis=0))
    return True


def _monument(m, extra):
    """Original full-length bronzed Lenin monument on a granite plinth."""
    pedestal=(.48,.46,.43)
    pale=(.64,.63,.57)

    # Granite civic square and a three-step approach.
    m.box(0,0,.026,.87,.018,.69,MORTAR)
    for x in range(-4,5):
        for z in range(-3,4):
            shade=.54 + .026*((x*31 + z*11)%4)
            m.box(x*.092,.016,z*.090+.026,.089,.009,.087,
                  (shade,shade*.985,shade*.907))
    m.box(0,.026,.004,.52,.036,.42,pale)
    m.box(0,.061,-.018,.443,.031,.354,STONE)
    m.box(0,.091,-.029,.367,.039,.30,pedestal)
    m.box(0,.13,-.035,.304,.265,.255,pedestal)
    m.box(0,.392,-.035,.349,.033,.297,pale)
    m.box(0,.421,-.035,.280,.019,.249,pedestal)
    m.box(0,.229,.096,.222,.073,.014,(.34,.34,.31))
    strokes = {
      'Л':[((0,0),(.35,1)),((.35,1),(.85,1)),((.85,1),(.85,0))],
      'Е':[((0,0),(0,1)),((0,1),(.85,1)),((0,.52),(.68,.52)),((0,0),(.85,0))],
      'Н':[((0,0),(0,1)),((.82,0),(.82,1)),((0,.51),(.82,.51))],
      'И':[((0,0),(0,1)),((.82,0),(.82,1)),((0,0),(.82,1))],
    }
    for i,letter in enumerate('ЛЕНИН'):
        x=-.087+i*.036
        for (u,v),(q,w) in strokes[letter]:
            m.limb((x+.028*u,.249+.031*v,.104),
                   (x+.028*q,.249+.031*w,.104),.0025,.0018,(.76,.75,.66))

    # Approach the reference pose as a civic bronze: straight addressing
    # arm, head turned along it, the other hand closing over the pocket.
    # Slightly warm highlights over deep olive-grey keep the sculptural
    # volumes legible without separate, plastic-looking skin and clothes.
    bronze,edge,relief,recess=SCULPTURE_SWATCHES
    figure_start=len(m.v)
    for sign, shift_z in ((-1,.035),(1,-.034)):
        x=sign*.052
        m.loft([
            (x,.440,shift_z+.021,.032,.069),
            (x,.446,shift_z+.023,.035,.071),
            (x,.452,shift_z+.024,.035,.070),
            (x,.460,shift_z+.027,.034,.063),
            (x,.474,shift_z+.004,.028,.041),
            (x,.492,shift_z-.005,.022,.026),
            (x+sign*.004,.535,shift_z-.007,.024,.027),
            (x+sign*.007,.585,shift_z-.001,.029,.031),
            (x+sign*.008,.626,shift_z+.004,.031,.034),
            (x+sign*.006,.669,shift_z-.001,.034,.036),
            (x+sign*.002,.716,shift_z-.007,.038,.040),
            (x-sign*.001,.756,shift_z-.014,.045,.043),
            (x-sign*.004,.803,shift_z-.017,.046,.048),
        ],bronze,28,exponent=lambda y: min(1.,.51+max(0.,y-.452)/.064))
        m.limb((x,.531,shift_z+.019),(x+sign*.005,.588,shift_z+.029),
               .0028,.0032,edge)

    # Central waistcoat; the heavy overcoat remains genuinely open. Its
    # hem and trailing cloth are generated as a shell, not a series of
    # oval primitives stuck to a torso.
    m.loft([
        (0,.731,-.021,.067,.042),
        (-.003,.773,-.022,.076,.052),
        (-.002,.826,-.025,.074,.057),
        (.002,.880,-.028,.087,.063),
        (.006,.920,-.030,.102,.062),
        (.006,.939,-.030,.101,.060),
        (.008,.958,-.030,.075,.046),
        (.009,.980,-.029,.032,.030),
    ],bronze,26)

    cloth = [
        (.600,-.009,-.058,.119,.060,45),
        (.620,-.007,-.058,.125,.065,43),
        (.665,-.005,-.052,.118,.069,40),
        (.712,-.003,-.041,.103,.071,35),
        (.765,-.002,-.033,.096,.071,29),
        (.821,-.004,-.028,.095,.073,24),
        (.879,0,-.030,.103,.075,22),
        (.922,.005,-.030,.112,.073,28),
        (.939,.006,-.031,.112,.070,33),
        (.956,.008,-.031,.099,.062,42),
        (.977,.009,-.029,.045,.045,61),
    ]
    rings = 34
    rows = []
    for y,cx,cz,rx,rz,opening in cloth:
        row=[]
        swell = max(0.,(.89-y))/.30
        for i in range(rings+1):
            t=np.radians(90+opening)+(tau-np.radians(2*opening))*i/rings
            # Folds vary in amplitude down the drape, while remaining
            # continuous through the upper shoulder and waist.
            hip = np.exp(-((y-.753)/.088)**2)
            ridge = .006*hip*cos(4*t+18*y) + .002*hip*cos(8*t-29*y)
            fold=swell*(.004*cos(7*t+3*y)+.0027*cos(13*t-4*y))+ridge
            hemi=.020*swell*sin(t-.42) + .008*swell*cos(3*t)
            row.append((cx+(rx+fold)*cos(t),y+hemi,cz+(rz+fold)*sin(t)))
        rows.append(row)
    for j in range(len(rows)-1):
        for i in range(rings):
            a,b,c,d=rows[j][i],rows[j+1][i],rows[j+1][i+1],rows[j][i+1]
            m.face([a,b,c,d],bronze)
            m.face([d,c,b,a],relief)
    for side in (0,-1):
        for lower,upper in zip(rows,rows[1:]):
            m.limb(lower[side],upper[side],.0036,.0032,edge)
    # Broad rolled lapels, the shirt triangle, tie and three small buttons.
    m.face([(-.028,.962,.026),(.008,.912,.041),(.039,.961,.026)],edge)
    m.face([(-.062,.951,.021),(-.036,.883,.043),(.004,.846,.047)],relief)
    m.face([(.067,.955,.022),(.006,.846,.047),(.044,.900,.049)],edge)
    m.limb((.009,.953,.039),(.009,.896,.042),.005,.004,recess)
    for i in range(3):
        m.ellipsoid((.010,.874-i*.032,.035),(.004,.004,.0025),relief,rings=6,sides=8)
    m.limb((-.077,.786,.026),(-.037,.794,.044),.0035,.0035,edge)

    # Idle hand at the open coat pocket, with relaxed low elbow.
    m.loft([
        (-.054,.928,-.033,.026,.030),(-.085,.924,-.033,.038,.038),
        (-.105,.897,-.028,.037,.036),
        (-.118,.858,-.020,.035,.034),(-.125,.819,-.009,.035,.032),
        (-.118,.794,.015,.031,.029),(-.097,.781,.032,.025,.023),
        (-.074,.782,.040,.019,.018),
    ],bronze,22,orient=True)
    m.loft([
        (-.076,.781,.039,.019,.016),(-.064,.780,.050,.018,.014),
        (-.055,.775,.054,.014,.011),(-.048,.770,.052,.007,.007),
    ],edge,16,orient=True)

    # The outstretched arm barely bends, and the sleeve thickens at its
    # shoulder then narrows through the elbow into a turned stone cuff.
    m.loft([
        (.046,.931,-.035,.027,.029),(.082,.933,-.034,.038,.035),
        (.118,.939,-.032,.041,.036),
        (.160,.948,-.024,.039,.035),(.198,.956,-.019,.034,.033),
        (.230,.963,-.016,.031,.028),(.269,.972,-.009,.029,.026),
        (.310,.981,-.003,.025,.023),(.346,.990,.003,.021,.020),
        (.364,.994,.006,.019,.018),
    ],bronze,24,orient=True)
    m.loft([
        (.352,.991,.004,.020,.019),(.362,.994,.006,.019,.018),
        (.371,.997,.008,.016,.017),
    ],relief,18,orient=True)
    m.loft([
        (.367,.996,.008,.016,.015),(.384,1.001,.012,.022,.011),
        (.404,1.006,.016,.023,.009),(.419,1.006,.019,.018,.008),
    ],edge,18,orient=True)
    # Palm stands sideways, with straight grouped fingers and an
    # articulated lower thumb rather than a clenched-hand oval.
    for i,length in enumerate((.029,.037,.033,.025)):
        y=1.023-i*.010
        m.loft([
            (.408,y,.017,.007,.007),(.425,y+.002,.020,.006,.006),
            (.419+length,y+.002,.023,.0048,.0048),
            (.422+length,y+.001,.023,.0025,.0029),
        ],edge,10,orient=True)
    m.limb((.388,.991,.020),(.411,.983,.026),.008,.007,edge)
    m.limb((.407,.984,.025),(.425,.987,.027),.005,.005,edge)

    # The face is modeled in its own coordinate frame; rotating both
    # positions and normals turns the whole sculpted portrait as a unit.
    begin = len(m.v)
    if not _portrait(m, bronze, relief):
        # Keep the application relocatable without its optional art asset.
        m.loft([
            (.009,.957,-.030,.032,.035),(.010,.984,-.026,.028,.031),
            (.011,1.016,-.020,.035,.043),(.011,1.037,-.021,.044,.046),
            (.011,1.068,-.025,.044,.043),(.011,1.084,-.027,.047,.044),
            (.011,1.111,-.030,.026,.025),(.011,1.119,-.031,.006,.008),
        ],bronze,32)
    pivot=np.array([.011,1.007,-.025])
    t=np.radians(34)
    turn=np.array([[cos(t),0,sin(t)],[0,1,0],[-sin(t),0,cos(t)]])
    for i in range(begin,len(m.v)):
        m.v[i]=pivot+turn@(m.v[i]-pivot)
        m.n[i]=turn@m.n[i]
    # Facades face +z, so put the extended right arm on the viewer's left.
    # Reflect both the geometry and its normals, and keep triangles CCW.
    mirror=np.array([-1.,1.,1.])
    for i in range(figure_start,len(m.v),3):
        for data in (m.v,m.n):
            data[i:i+3]=[v*mirror for v in (data[i],data[i+2],data[i+1])]
        m.c[i+1],m.c[i+2]=m.c[i+2],m.c[i+1]
    for side in (-1,1):
        # Short granite bollards along the margins.
        for z in (.19,-.17) if extra else (.19,):
            m.column(side*.354,z,[(.026,.018,.018),(.074,.014,.014),
                                  (.081,.013,.013)],pedestal,10)


_BUILDERS = {'manor': _manor, 'izba': _izba, 'castle': _castle, 'tower': _tower,
             'skyscraper': _skyscraper, 'lenin': _monument}


@lru_cache(maxsize=48)
def _structure(kind, base_y, scale, richness):
    model = Model()
    _BUILDERS[kind](model, richness)
    vertices = np.asarray(model.v, dtype=np.float32)*scale
    vertices[:,1] += base_y
    result = vertices, np.asarray(model.n, dtype=np.float32), np.asarray(model.c, dtype=np.float32)
    for array in result:
        array.setflags(write=False)
    return result


def make_structure(kind, base_y, scale, richness=0):
    """Return one renderer-compatible mesh, or no meshes for the empty slot."""
    if kind not in _BUILDERS:
        return []
    return [_structure(kind, base_y, scale, min(5, max(0, int(richness))))]
