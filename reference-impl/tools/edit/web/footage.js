/* footage.js - page helper for frames derived by tools/edit/derive.py (work card F1).
 * No dependencies. Copy it into the film's page folder with `derive.py install-js <page_dir>`; never link it across folders.
 *
 *   const clip = Footage.load("footage/cam1.frames.json");   // returns at once; the clip loads in the background
 *   window.__ready = Footage.ready();                         // resolves when every image of every clip has decoded
 *   window.__setTime = (t) => { const img = clip.frameAt(t - clipStart); if (img) ctx.drawImage(img, 0, 0); };
 *
 * clip.frameAt(t_local): the image shown at local time t_local seconds, index floor(t*fps + 1e-6) clamped to
 * [0, count-1] (the 1e-6 keeps k/fps from landing on k-1 through float error). A still returns its one image for any t.
 * Returns null before the clip is ready. The manifest is read through a <script> tag on <name>.frames.js, because a
 * file:// page cannot fetch() JSON; the .frames.json is the authoritative copy and derive.py verify checks they agree.
 * Pure function of t: no timers, no state that depends on call order.
 */
(function (root) {
  "use strict";
  var clips = [];

  function Clip(manifestUrl) {
    this.url = manifestUrl;
    this.manifest = null;
    this.images = [];
    this.count = 0;
    this.fps = null;
    this.still = false;
    var self = this;
    this.ready = loadManifest(manifestUrl).then(function (m) {
      self.manifest = m;
      self.count = m.count;
      self.fps = m.fps;
      self.still = m.kind === "still";
      if (m.schema !== "footage-frames/1") throw new Error("footage: unknown manifest schema in " + manifestUrl);
      var base = new URL(manifestUrl.replace(/\.json$/, ".js"), document.baseURI).href;
      var jobs = [];
      for (var i = 0; i < m.count; i++) {
        var img = new Image();
        img.src = new URL(m.frames_dir + "/" + pad(i) + "." + m.ext, base).href;
        self.images.push(img);
        jobs.push(decode(img));
      }
      return Promise.all(jobs);
    }).then(function () { return self; });
  }

  function pad(i) { var s = String(i); while (s.length < 5) s = "0" + s; return s; }

  function decode(img) {
    var fail = function () { throw new Error("footage: image failed to load: " + img.src); };
    if (img.decode) return img.decode().catch(fail);
    return new Promise(function (res, rej) { img.onload = res; img.onerror = function () { try { fail(); } catch (e) { rej(e); } }; });
  }

  function loadManifest(url) {
    var jsUrl = new URL(url.replace(/\.json$/, ".js"), document.baseURI).href;
    return new Promise(function (resolve, reject) {
      var s = document.createElement("script");
      s.onload = function () {
        var m = (root.__footageManifests || {})[s.src];
        if (!m) reject(new Error("footage: manifest script did not register " + jsUrl)); else resolve(m);
      };
      s.onerror = function () { reject(new Error("footage: cannot load " + jsUrl)); };
      s.src = jsUrl;
      document.head.appendChild(s);
    });
  }

  Clip.prototype.frameAt = function (tLocal) {
    if (!this.manifest || !this.images.length) return null;
    if (this.still) return this.images[0];
    var i = Math.floor(tLocal * this.fps + 1e-6);
    if (!(i >= 0)) i = 0;                        // also catches NaN
    if (i > this.count - 1) i = this.count - 1;
    return this.images[i];
  };

  Clip.prototype.indexAt = function (tLocal) {
    if (this.still) return 0;
    var i = Math.floor(tLocal * this.fps + 1e-6);
    return !(i >= 0) ? 0 : Math.min(i, this.count - 1);
  };

  root.Footage = {
    load: function (manifestUrl) { var c = new Clip(manifestUrl); clips.push(c); return c; },
    ready: function () { return Promise.all(clips.map(function (c) { return c.ready; })); },
    version: 1
  };
})(window);
