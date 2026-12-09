function hero() {
  return (
    <div className="mb-8 flex max-w-3xl flex-1 flex-col justify-end text-slate-50">
      <span className="mb-4 w-fit rounded-full border border-white/50 bg-white/15 px-4 py-1 text-xs font-bold uppercase tracking-[0.2em] backdrop-blur-sm">
        Wanderlust | Experience V2
      </span>
      <h1 className="cursor-text text-3xl font-extrabold leading-tight md:text-5xl">
        Find the place that moves you.
      </h1>
      <p className="my-4 max-w-2xl cursor-text text-base leading-relaxed md:text-lg">
        New journeys, local stories, and unforgettable views - your next adventure starts here.
      </p>
      <div className="cursor-text text-sm font-semibold uppercase tracking-widest md:text-base">
        Explore somewhere new
      </div>
    </div>
  );
}

export default hero;
